import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from recipes import RecipeStore, parse_html, public_address, validate_url
from recipe_video import VideoJobs, evidence, extract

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
