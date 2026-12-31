import base64
import io
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from recipes import RecipeStore, parse_html, public_address, validate_url
from recipe_video import VideoJobs, ContextLimit, evidence, extract, extract_grocery_photo, local_post
from urllib.error import HTTPError
from PIL import Image

DRAFT = {"title":"Test tomato pasta", "ingredients":["2 cups pasta","1 tsp salt"], "steps":["Cook pasta."], "servings":2}


class RecipeTests(unittest.TestCase):
    def test_store_crud_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = RecipeStore(directory)
            item = store.save(DRAFT)
            self.assertEqual(RecipeStore(directory).all(), [item])
            changed = store.save({**item, "favorite":True}, item["id"])
            self.assertTrue(changed["favorite"])
            with self.assertRaises(ValueError): store.save({**DRAFT,"servings":0})
            with self.assertRaises(ValueError): store.save({**DRAFT,"photo":"../config.json"})
            with self.assertRaises(ValueError): store.save({**DRAFT,"ingredients":"bad"})
            store.delete(item["id"])
            self.assertEqual(store.all(), [])

    def test_json_ld(self):
        data = {"@graph":[{"@type":"WebPage"},{"@type":["Recipe"],"name":"Tomato &amp; pasta",
                "recipeYield":"4 servings","recipeIngredient":["2 cups pasta"],
                "recipeInstructions":[{"@type":"HowToSection","itemListElement":[{"text":"<b>Cook</b> pasta."}]}],
                "recipeCategory":["Dinner"], "totalTime":"PT20M"}]}
        draft = parse_html('<script type="application/ld+json">'+json.dumps(data)+'</script>',"https://example.com/recipe")
        self.assertEqual(draft["title"],"Tomato & pasta")
        self.assertEqual(draft["steps"],["Cook pasta."])
        self.assertEqual(draft["servings"],4)
        self.assertEqual(draft["source"],"https://example.com/recipe")
        with self.assertRaises(ValueError): parse_html("<html></html>", "https://example.com")

    def test_ssrf(self):
        for bad in ["file:///etc/passwd","https://person@example.com/","http://example.com:8080/","http://example.com/\n"]:
            with self.assertRaises(ValueError): validate_url(bad)
        for ip in ["127.0.0.1","10.0.0.2","169.254.169.254","192.168.0.4","::1","224.0.0.1"]:
            with patch("socket.getaddrinfo",return_value=[(0,0,0,"",(ip,80))]):
                with self.assertRaises(ValueError): public_address("example.com",80)

    def test_local_ai_draft(self):
        cfg = {"ollama_url":"http://localhost:11434","model":"vision"}
        with patch("recipe_video.local_post",return_value={"message":{"content":json.dumps(DRAFT)}}) as request:
            result = extract(cfg, transcript="Cook pasta")
            self.assertEqual(result["title"], DRAFT["title"])
            self.assertIn("AI draft",result["notes"])
            self.assertIn("Cook pasta",request.call_args.args[1].decode())
        with self.assertRaises(ValueError): extract({}, transcript="test")

    def test_photo_recipe_partial_review(self):
        cfg={"ollama_url":"http://localhost:11434","model":"vision"}
        photo=io.BytesIO()
        Image.new("RGB",(2500,1400),"white").save(photo,"PNG")
        reply={"message":{"content":json.dumps({"title":None,"ingredients":["2 eggs","1 cup flour"],"steps":[],"servings":"unknown"})}}
        with patch("recipe_video.local_post",return_value=reply) as post:
            result=extract(cfg,image=photo.getvalue())
        self.assertEqual(result["title"],"")
        self.assertEqual(result["ingredients"],["2 eggs","1 cup flour"])
        self.assertEqual(result["steps"],[])
        self.assertIsNone(result["servings"])
        self.assertIn("add missing title, directions",result["notes"])
        payload=json.loads(post.call_args.args[1])
        image=Image.open(io.BytesIO(base64.b64decode(payload["messages"][0]["images"][0])))
        self.assertEqual(image.format,"JPEG")
        self.assertEqual(max(image.size),2048)
        with self.assertRaises(ValueError): extract(cfg,image=b"invalid")
        with patch("recipe_video.local_post",return_value={"message":{"content":'{"title":"Something","ingredients":[],"steps":[]}'}}):
            with self.assertRaisesRegex(ValueError,"usable ingredients"): extract(cfg,transcript="nothing")

    def test_context_retry_retains_transcript(self):
        cfg={"ollama_url":"http://localhost:11434","model":"vision"}
        stages=[]
        response={"message":{"content":json.dumps(DRAFT)}}
        with patch("recipe_video.evidence",return_value=(list("abcdefgh"),"Whisper words")), patch("recipe_video.local_post",side_effect=[ContextLimit("limit"),response]) as post:
            result=extract(cfg,path="video",progress=lambda stage,**kw:stages.append(stage))
        first,second=[json.loads(c.args[1])["messages"][0] for c in post.call_args_list]
        self.assertEqual(len(first["images"]),8)
        self.assertEqual(second["images"],list("aceg"))
        self.assertEqual(first["content"],second["content"])
        self.assertIn("Whisper words",second["content"])
        self.assertIn("Used 4 of 8",result["notes"])
        self.assertTrue(any("Retrying" in x for x in stages))

    def test_safe_backend_error(self):
        err=HTTPError("http://localhost:11434/api/chat",400,"Bad request",{},io.BytesIO(b'{"error":"request exceeds available context size; secret"}'))
        with patch("recipe_video.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect=err
            with self.assertRaises(ContextLimit) as raised:
                local_post("http://localhost:11434/api/chat",b"{}","application/json")
        self.assertNotIn("secret",str(raised.exception))

    def test_failed_job_preserves_transcript_and_stage(self):
        jobs=VideoJobs({"ollama_url":"http://localhost:11434","model":"vision"})
        key=jobs.reserve()
        def fail(*args,**kwargs):
            kwargs["progress"]("Audio transcription complete",transcript="2 eggs")
            kwargs["progress"]("Extracting recipe with Ollama")
            raise ValueError("Ollama failed.")
        with patch("recipe_video.extract",side_effect=fail):
            jobs.start(key,transcript="test")
            for _ in range(50):
                if jobs.get(key)["state"]=="error": break
                time.sleep(.01)
        self.assertEqual(jobs.get(key)["transcript"],"2 eggs")
        self.assertEqual(jobs.get(key)["stage"],"Extracting recipe with Ollama")
        self.assertEqual(jobs.get(key)["error"],"Ollama failed.")

    def test_grocery_photo_vision(self):
        cfg = {"ollama_url":"http://localhost:11434","model":"vision"}
        photo = io.BytesIO()
        Image.new("RGB",(2300,1200),"white").save(photo,"PNG")
        draft = {"items":[" 2 lbs beef ","1 gallon milk"],"notes":"Check handwriting."}
        with patch("recipe_video.local_post",return_value={"message":{"content":json.dumps(draft)}}) as request:
            result = extract_grocery_photo(cfg, photo.getvalue())
            self.assertEqual(result,{"items":["2 lbs beef","1 gallon milk"],"notes":"Check handwriting."})
            self.assertEqual(request.call_args.args[0],"http://localhost:11434/api/chat")
            payload = json.loads(request.call_args.args[1])
            self.assertEqual(payload["model"],"vision")
            image = Image.open(io.BytesIO(base64.b64decode(payload["messages"][0]["images"][0])))
            self.assertEqual(image.format,"JPEG")
            self.assertEqual(max(image.size),2048)
        for invalid in [{"items":"milk"},{"items":["a\nb"]},{"items":[1]},{"items":["x"]*101}]:
            with patch("recipe_video.local_post",return_value={"message":{"content":json.dumps(invalid)}}):
                with self.assertRaises(ValueError): extract_grocery_photo(cfg, photo.getvalue())
        with self.assertRaises(ValueError): extract_grocery_photo(cfg,b"not an image")

    def test_grocery_job(self):
        jobs = VideoJobs({"ollama_url":"http://localhost:11434","model":"vision"})
        key = jobs.reserve()
        with self.assertRaises(ValueError): jobs.reserve()
        draft = {"items":["Milk"],"notes":""}
        with patch("recipe_video.extract_grocery_photo",return_value=draft):
            jobs.start_grocery(key,b"photo")
            for _ in range(50):
                if jobs.get(key)["state"]=="done": break
                time.sleep(.01)
        self.assertEqual(jobs.get(key)["grocery"],draft)
        self.assertNotEqual(jobs.reserve(),key)

    def test_job(self):
        jobs = VideoJobs({"ollama_url":"http://localhost:11434","model":"vision"})
        key = jobs.reserve()
        with self.assertRaises(ValueError): jobs.reserve()
        with patch("recipe_video.extract",return_value=DRAFT):
            jobs.start(key,transcript="test")
            for _ in range(50):
                if jobs.get(key)["state"]=="done": break
                time.sleep(.01)
        self.assertEqual(jobs.get(key)["recipe"], DRAFT)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg missing")
    def test_actual_video_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"test.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=320x240:r=10","-t","2","-c:v","mpeg4",str(path)],check=True)
            frames, transcript = evidence(path,{})
            self.assertGreaterEqual(len(frames), 7)
            self.assertEqual(transcript,"")
