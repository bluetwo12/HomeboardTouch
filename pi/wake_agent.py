#!/usr/bin/env python3
"""Local, opt-in Homeboard microphone bridge. Only post-wake clips leave the Pi."""
import argparse
import base64
import hmac
import io
import json
import math
import os
from pathlib import Path
import secrets
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

RATE=16000
FRAME_MS=80
LEASE_SECONDS=6
WAIT_FRAMES=50      # 4 seconds to start speaking
MAX_FRAMES=125     # 10 seconds total
END_FRAMES=12      # ~1 second of silence
MIN_VOICE_FRAMES=3

class Capture:
    """Simple energy-based end-of-speech with a bounded pre-roll after the wake phrase."""
    def __init__(self, threshold):
        self.threshold=threshold
        self.frames=[]
        self.voiced=0
        self.silent=0
    def push(self, frame, rms):
        self.frames.append(frame)
        if rms>=self.threshold:
            self.voiced+=1
            self.silent=0
        else:
            self.silent+=1
        if self.voiced<MIN_VOICE_FRAMES and len(self.frames)>=WAIT_FRAMES:
            return "empty"
        if len(self.frames)>=MAX_FRAMES or (self.voiced>=MIN_VOICE_FRAMES and self.silent>=END_FRAMES):
            return "ready" if self.voiced>=MIN_VOICE_FRAMES else "empty"
        return "recording"
    def wav(self):
        out=io.BytesIO()
        with wave.open(out,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE)
            w.writeframes(b"".join(self.frames))
        return out.getvalue()

class Bridge:
    def __init__(self, phrase, clock=time.monotonic):
        self.lock=threading.RLock()
        self.clock=clock
        self.phrase=phrase
        self.owner=None
        self.deadline=0
        self.enabled=False
        self.status="paused"
        self.clip=None
        self.generation=0
    def expire(self):
        if self.owner and self.clock()>=self.deadline:
            self.owner=None;self.enabled=False;self.clip=None;self.status="paused";self.generation+=1
    def snapshot(self):
        with self.lock:
            self.expire()
            return self.enabled, self.generation
    def set_status(self, status, generation):
        with self.lock:
            self.expire()
            if self.enabled and self.generation==generation:self.status=status
    def publish(self, clip, generation):
        with self.lock:
            self.expire()
            if self.enabled and self.generation==generation:
                self.clip=clip;self.status="ready";self.enabled=False
    def poll(self, owner, listen):
        with self.lock:
            self.expire()
            if self.owner and self.owner!=owner:
                raise ValueError("Another Homeboard tab is using this microphone.")
            self.owner=owner
            self.deadline=self.clock()+LEASE_SECONDS
            if not listen:
                if self.enabled or self.clip:
                    self.generation+=1
                self.enabled=False;self.clip=None;self.status="paused"
            elif self.clip is not None:
                result={"phrase":self.phrase,"state":"ready","audio":base64.b64encode(self.clip).decode("ascii")}
                self.clip=None;self.enabled=False;self.status="paused";self.generation+=1
                return result
            elif not self.enabled:
                self.enabled=True;self.status="starting";self.generation+=1
            return {"phrase":self.phrase,"state":self.status}
    def release(self, owner):
        with self.lock:
            if self.owner==owner:
                self.owner=None;self.enabled=False;self.clip=None;self.status="paused";self.generation+=1

def handler_for(bridge, origin, key):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def allowed(self):
            return self.headers.get("Origin")==origin and self.headers.get("Host")=="127.0.0.1:8765"
        def reply(self, status, payload=None):
            body=json.dumps(payload or {}).encode()
            self.send_response(status)
            if self.allowed():
                self.send_header("Access-Control-Allow-Origin",origin)
                self.send_header("Vary","Origin")
                self.send_header("Access-Control-Allow-Methods","POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers","Content-Type, X-Homeboard-Wake-Key")
                self.send_header("Access-Control-Allow-Private-Network","true")
            self.send_header("Content-Type","application/json")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
        def do_OPTIONS(self):
            self.reply(200 if self.allowed() and self.path in ("/poll","/release") else 403)
        def do_POST(self):
            if not self.allowed() or not hmac.compare_digest(self.headers.get("X-Homeboard-Wake-Key",""),key):
                return self.reply(403,{"error":"Wake helper pairing key or origin is incorrect."})
            if self.path not in ("/poll","/release") or self.headers.get_content_type()!="application/json":
                return self.reply(404,{"error":"Unknown wake helper request."})
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=1024:raise ValueError
                self.connection.settimeout(3)
                data=json.loads(self.rfile.read(length));owner=data["owner"]
                if not isinstance(owner,str) or not 1<=len(owner)<=100:raise ValueError
                if self.path=="/release":
                    bridge.release(owner);return self.reply(200,{"state":"paused"})
                if type(data.get("listen")) is not bool:raise ValueError
            except (ValueError,KeyError,TypeError,OSError):
                return self.reply(400,{"error":"Invalid wake helper request."})
            try:self.reply(200,bridge.poll(owner,data["listen"]))
            except ValueError as exc:self.reply(409,{"error":str(exc)})
    return Handler

def run_microphone(bridge, args, model):
    import numpy as np
    import sounddevice as sd
    from scipy.signal import resample_poly
    block=args.rate*FRAME_MS//1000
    divisor=math.gcd(args.rate,RATE)
    while True:
        active,generation=bridge.snapshot()
        if not active:
            time.sleep(.1);continue
        try:
            model.reset()
            with sd.RawInputStream(samplerate=args.rate,blocksize=block,dtype="int16",channels=1,device=args.device) as stream:
                bridge.set_status("listening",generation)
                capture=None;noise=80.0;skip=0
                while bridge.snapshot()==(True,generation):
                    raw,overflow=stream.read(block)
                    if overflow:
                        if capture:
                            bridge.set_status("listening",generation);capture=None
                        model.reset();continue
                    if bridge.snapshot()!=(True,generation):break
                    frame=np.frombuffer(raw,dtype=np.int16)
                    if args.rate!=RATE:
                        frame=np.clip(resample_poly(frame.astype(np.float32),RATE//divisor,args.rate//divisor),-32768,32767).astype(np.int16)
                    if len(frame)!=RATE*FRAME_MS//1000:continue
                    rms=float(np.sqrt(np.mean(frame.astype(np.float32)**2)))
                    if skip:
                        skip-=1;continue
                    if capture is None:
                        noise=.99*noise+.01*min(rms,400)
                        prediction=model.predict(frame)
                        if max(prediction.values(),default=0)>=args.threshold:
                            bridge.set_status("recording",generation)
                            if not args.no_beep:
                                try:
                                    # Optional short acknowledgment tone; no spoken audio enters the detector.
                                    tone=(np.sin(2*np.pi*880*np.arange(1600)/16000)*.07).astype(np.float32)
                                    sd.play(tone,16000,blocking=False)
                                except Exception:pass
                            skip=3
                            capture=Capture(max(args.speech_rms,noise*2.4))
                    else:
                        outcome=capture.push(frame.astype("<i2").tobytes(),rms)
                        if outcome=="ready":
                            bridge.publish(capture.wav(),generation);break
                        if outcome=="empty":
                            capture=None;model.reset();bridge.set_status("listening",generation)
        except Exception as exc:
            bridge.set_status("microphone unavailable",generation)
            print("Wake microphone error:",type(exc).__name__,flush=True)
            time.sleep(2)

def read_key(path):
    path=Path(path).expanduser()
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:f.write(secrets.token_urlsafe(32)+"\n")
    except FileExistsError:pass
    key=path.read_text().strip()
    if len(key)<24:raise ValueError("Wake pairing key file must contain at least 24 characters.")
    return key

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin",help="Exact HTTPS Homeboard origin, no trailing slash")
    parser.add_argument("--key-file",default="~/.config/homeboard/wake-key")
    parser.add_argument("--model",default="hey_jarvis",help="OpenWakeWord pretrained model name or local ONNX file")
    parser.add_argument("--phrase",default="Hey Jarvis",help="Display label matching the actual model")
    parser.add_argument("--device",help="PortAudio input device name or numeric ID")
    parser.add_argument("--rate",type=int,default=16000,choices=(16000,32000,44100,48000))
    parser.add_argument("--threshold",type=float,default=.55)
    parser.add_argument("--speech-rms",type=float,default=180)
    parser.add_argument("--no-beep",action="store_true")
    parser.add_argument("--list-devices",action="store_true")
    args=parser.parse_args()
    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices());return
    if not args.origin:parser.error("--origin is required")
    parts=urlsplit(args.origin)
    if parts.scheme!="https" or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        parser.error("use the exact HTTPS Homeboard origin, without a trailing slash")
    if not 0<args.threshold<=1 or not 30<=args.speech_rms<=3000:parser.error("invalid thresholds")
    if args.device and args.device.isdigit():args.device=int(args.device)
    # Download the pre-trained model assets separately during installation.
    from openwakeword.model import Model
    model=Model(wakeword_models=[args.model],inference_framework="onnx")
    key=read_key(args.key_file)
    bridge=Bridge(args.phrase)
    server=ThreadingHTTPServer(("127.0.0.1",8765),handler_for(bridge,args.origin,key))
    threading.Thread(target=run_microphone,args=(bridge,args,model),daemon=True).start()
    print("Wake helper ready on 127.0.0.1:8765. Pairing key file:",Path(args.key_file).expanduser(),flush=True)
    print("Wake phrase:",args.phrase,"— microphone opens only while a paired browser enables listening.",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=="__main__":main()
