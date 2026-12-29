"""Normalize bounded browser voice recordings and reject near-silence before ASR."""
import array
import io
import math
import subprocess
import sys
import tempfile
import wave

RATE = 16000
FORMATS = {"audio/webm": "matroska", "audio/ogg": "ogg", "audio/mp4": "mov", "audio/wav": "wav"}
MAX_CLIP_SECONDS = 12
MAX_BYTES = 2 * 1024 * 1024


def level_db(value):
    return round(20 * math.log10(max(1, value) / 32768), 1)


def normalize_voice(audio, kind):
    if kind not in FORMATS or not 0 < len(audio) <= MAX_BYTES:
        raise ValueError("Record a short microphone clip (up to 2 MiB).")
    try:
        # Seekable temporary input also handles browser MP4 containers reliably.
        with tempfile.NamedTemporaryFile(prefix="homeboard-voice-") as file:
            file.write(audio)
            file.flush()
            result = subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-threads", "1",
                 "-protocol_whitelist", "file,pipe", "-f", FORMATS[kind], "-i", file.name,
                 "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(RATE), "-t", str(MAX_CLIP_SECONDS),
                 "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=15,
            )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Could not decode the microphone recording. Try recording again or select another microphone.") from None
    samples = array.array("h")
    samples.frombytes(result.stdout)
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) < RATE * .35:
        raise ValueError("The microphone clip was too short. Speak for a second or two and then stop recording.")
    # Remove constant DC bias before measuring. Require some audible energy in a short
    # window, not a high average volume (speech includes pauses).
    mean = round(sum(samples) / len(samples))
    samples = array.array("h", (max(-32768,min(32767,v-mean)) for v in samples))
    peak = max(abs(v) for v in samples)
    rms = math.sqrt(sum(v*v for v in samples) / len(samples))
    window = RATE // 10
    max_rms = max(math.sqrt(sum(v*v for v in samples[i:i+window]) / len(samples[i:i+window]))
                  for i in range(0,len(samples),window))
    if peak < 100 or max_rms < 35:
        raise ValueError("Microphone audio is nearly silent. Check the selected microphone, its volume and the recording playback.")
    # Only boost genuinely low input, by no more than 4x. Never clip or alter
    # normal-volume audio. This is not a voice-activity classifier.
    gain = min(4.0, max(1.0, 8192 / peak))
    if gain > 1:
        samples = array.array("h", (round(v*gain) for v in samples))
    if sys.byteorder != "little":
        samples.byteswap()
    output = io.BytesIO()
    with wave.open(output,"wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.tobytes())
    return output.getvalue(), {"seconds":round(len(samples)/RATE,1),
        "peak_dbfs":level_db(peak),"rms_dbfs":level_db(rms),"gain":round(gain,2)}
