import array
import io
import math
import shutil
import unittest
import wave
from voice_audio import normalize_voice

def clip(amplitude, seconds=1, rate=48000):
    out=io.BytesIO()
    with wave.open(out,"wb") as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(rate)
        wav.writeframes(array.array("h",(round(amplitude*math.sin(i*.07)) for i in range(round(rate*seconds)))).tobytes())
    return out.getvalue()

@unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required for audio decoder tests")
class VoiceAudioTests(unittest.TestCase):
    def test_silence_rejected(self):
        with self.assertRaisesRegex(ValueError,"nearly silent"):normalize_voice(clip(0),"audio/wav")
        with self.assertRaisesRegex(ValueError,"too short"):normalize_voice(clip(5000,.1),"audio/wav")
        with self.assertRaisesRegex(ValueError,"decode"):normalize_voice(b"invalid","audio/webm")
    def test_low_volume_is_bounded_and_mono(self):
        audio,stats=normalize_voice(clip(250),"audio/wav")
        self.assertEqual(stats["gain"],4)
        self.assertAlmostEqual(stats["seconds"],1)
        with wave.open(io.BytesIO(audio)) as wav:
            self.assertEqual(wav.getframerate(),16000)
            self.assertEqual(wav.getnchannels(),1)
            self.assertEqual(wav.getsampwidth(),2)
        _,stats=normalize_voice(clip(16000),"audio/wav")
        self.assertEqual(stats["gain"],1)
