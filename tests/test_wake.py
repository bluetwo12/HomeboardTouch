import importlib.util
import io
import json
from pathlib import Path
import threading
import unittest
import wave
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch, MagicMock
from local_assistant import speak

spec=importlib.util.spec_from_file_location("wake_agent",Path(__file__).resolve().parents[1]/"pi"/"wake_agent.py")
wake=importlib.util.module_from_spec(spec);spec.loader.exec_module(wake)

class WakeTests(unittest.TestCase):
    def test_capture_end_of_speech_and_wav(self):
        c=wake.Capture(200)
        raw=bytes(2560)
        for _ in range(4):self.assertEqual(c.push(raw,350),"recording")
        for _ in range(11):self.assertEqual(c.push(raw,20),"recording")
        self.assertEqual(c.push(raw,20),"ready")
        with wave.open(io.BytesIO(c.wav())) as w:
            self.assertEqual(w.getframerate(),16000);self.assertEqual(w.getnchannels(),1)
        c=wake.Capture(200)
        for _ in range(wake.WAIT_FRAMES-1):self.assertEqual(c.push(raw,0),"recording")
        self.assertEqual(c.push(raw,0),"empty")
    def test_lease_expiry_and_clip_only_once(self):
        now=[5]
        b=wake.Bridge("Hey Jarvis",lambda:now[0])
        self.assertEqual(b.snapshot(),(False,0))
        self.assertEqual(b.poll("tab",True)["state"],"starting")
        active,generation=b.snapshot();self.assertTrue(active)
        with self.assertRaises(ValueError):b.poll("other",True)
        b.publish(b"test",generation)
        self.assertEqual(b.poll("tab",True)["audio"],"dGVzdA==")
        self.assertNotIn("audio",b.poll("tab",True))
        now[0]+=7
        self.assertFalse(b.snapshot()[0])
        b.publish(b"stale",generation)
        self.assertNotIn("audio",b.poll("tab",True))
        b.release("tab");self.assertFalse(b.snapshot()[0])
    def test_bridge_cors_and_key(self):
        b=wake.Bridge("Hey Jarvis")
        server=ThreadingHTTPServer(("127.0.0.1",0),wake.handler_for(b,"https://homeboard.example","secret-key"))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            def post(origin,key,path="/poll"):
                conn=HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                conn.request("POST",path,json.dumps({"owner":"tab","listen":True}),{"Host":"127.0.0.1:8765","Origin":origin,"Content-Type":"application/json","X-Homeboard-Wake-Key":key})
                r=conn.getresponse();value=(r.status,dict(r.getheaders()),json.loads(r.read()));conn.close();return value
            self.assertEqual(post("https://evil.example","secret-key")[0],403)
            self.assertEqual(post("https://homeboard.example","wrong")[0],403)
            self.assertFalse(b.snapshot()[0])
            code,headers,data=post("https://homeboard.example","secret-key")
            self.assertEqual(code,200);self.assertTrue(b.snapshot()[0])
            self.assertEqual(headers["Access-Control-Allow-Origin"],"https://homeboard.example")
            self.assertEqual(post("https://homeboard.example","secret-key","/release")[0],200)
            self.assertFalse(b.snapshot()[0])
        finally:server.shutdown();server.server_close();thread.join()
    def test_speech_uses_configured_local_url_and_wav(self):
        cfg={"recipe_ai":{"asr_url":"http://lyoton:8000/v1/audio/transcriptions"}}
        result=b"RIFF\x00\x00\x00\x00WAVEfake"
        response=MagicMock();response.__enter__.return_value.read.return_value=result
        opener=MagicMock();opener.open.return_value=response
        with patch("local_assistant.urllib.request.build_opener",return_value=opener):
            self.assertEqual(speak(cfg,{"text":"Hello"}),result)
            req=opener.open.call_args.args[0]
            self.assertEqual(req.full_url,"http://lyoton:8000/v1/audio/speech")
            self.assertEqual(json.loads(req.data)["voice"],"af_heart")
        with self.assertRaises(ValueError):speak(cfg,{"text":"x"*601})
