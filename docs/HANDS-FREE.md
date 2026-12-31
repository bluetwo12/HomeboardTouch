# Hands-free local assistant (Pi 5)

Homeboard uses **Hey Jarvis** by default, an existing OpenWakeWord English model.
The exact phrase **Hey Homeboard** requires a separately trained custom ONNX wake
model. Pass `--model /path/to/model.onnx --phrase "Hey Homeboard"` once you have
that model; changing the label alone does not change what the model detects.

## 1. Update the Unraid host

Pull the main branch, build, and recreate the Homeboard container with its
existing /data mount. The unified **Send** button works without any Pi helper.
Explicit timer, grocery and screen-navigation commands use fixed application
actions; other questions go to Ollama, which has no write tools. Task/reminder
creation opens the editor for confirmation; an active timer is never silently
replaced. The assistant does not place Walmart orders or delete household data.

## 2. Install the helper on a 64-bit Raspberry Pi OS

Run the following **on the Pi, not the Unraid host**, as the desktop/kiosk user. If the repo
is already cloned elsewhere, use that directory instead. A private repo may
require your normal GitHub access; alternatively copy its `pi/` directory from
the Unraid host and substitute its path below.

```bash
cd ~
git clone --branch main https://github.com/bluetwo12/HomeboardTouch.git homeboardtouch-wake
cd ~/homeboardtouch-wake
sudo apt update
sudo apt install -y python3-venv libportaudio2
python3 -m venv .wake-venv
.wake-venv/bin/pip install -r pi/requirements.txt
.wake-venv/bin/pip install --no-deps openwakeword==0.6.0
.wake-venv/bin/python -c 'import openwakeword.utils; openwakeword.utils.download_models(["hey_jarvis"])'
```

The separate install avoids forcing the unused TFLite runtime on newer Python
versions; inference uses ONNX. The model files are downloaded once from
OpenWakeWord's releases. No cloud wake-word service is used. The agent is
optional and not installed in the server container.

List microphones:

```bash
.wake-venv/bin/python pi/wake_agent.py --list-devices
```

Choose the TONOR input's device number or name, substituting your own input below
(omit `--device` to use the OS default):

```bash
.wake-venv/bin/python pi/wake_agent.py --origin https://homeboard.example
# Or with explicit device / rate, if the default microphone is wrong:
# .wake-venv/bin/python pi/wake_agent.py --origin https://homeboard.example --device 2 --rate 48000
```

Use the exact HTTPS origin of the dashboard on the Pi. Do not expose or proxy the
helper's port 8765 to the network. The helper binds only to 127.0.0.1 and accepts
requests only from the configured origin and pairing key. Keep its terminal
running. In another Pi terminal, show the pairing key:

```bash
cat ~/.config/homeboard/wake-key
```

Do not post this key publicly. It is saved with private file permissions and is
not sent to the Unraid host. In the **Pi browser**, sign into Homeboard at the exact same
HTTPS origin and open **Settings → Hands-free assistant on this device**.
Paste the key, choose whether to speak responses and include household context,
and click **Enable hands-free**. Approve Chromium's local-network/loopback
permission if prompted; current Chromium gates connections from HTTPS pages
to local services. Check the mic status and say **Hey Jarvis**, pause for the
short acknowledgment beep (or recording status), then speak the command.

An example: “Set a timer for five minutes.” The helper uses a 10-second maximum
recording and roughly a second of quiet to detect the end of speech. If the
speaker plays the beep through a different device, use `--no-beep` and watch
the recording state instead. For a quiet mic, `--speech-rms 100` lowers the
speech energy threshold; `--threshold 0.65` raises the wake confidence cutoff.
The end-of-speech detector is energy-based, so noisy kitchens can require tuning.

Listen state is per page session and starts **off** after reload. Press the
hands-free status button or Disable to stop. The helper closes its microphone
when the tab is hidden, the browser pauses it for push-to-talk or speech output,
or the six-second local lease expires. Only the post-wake clip is sent from
the helper to the browser, then to the existing authenticated transcription
endpoint; ordinary audio frames are analyzed and discarded locally.
Audio clips are not saved by the helper.

## 3. Spoken responses through Speaches

The default speech model is `speaches-ai/Kokoro-82M-v1.0-ONNX`, voice `af_heart`.
On **the Unraid host**, pre-download the model if needed with the Speaches model API
(the first request may otherwise trigger a download):

```bash
curl -X POST 'http://localhost:8000/v1/models/speaches-ai/Kokoro-82M-v1.0-ONNX'
```

Model availability varies by Speaches version. If that endpoint is rejected,
use your installed version's model management UI/API (see
https://speaches.ai/usage/text-to-speech/). Homeboard derives the speech URL
from the configured Speaches transcription endpoint (replacing
`/audio/transcriptions` with `/audio/speech`). Server config may override
`assistant_ai.tts_url`, `tts_model`, or `tts_voice`. The speech request is
authenticated and size-limited; the browser plays the WAV via its local speaker.
Use **Test spoken response** before enabling hands-free. If speech fails, the
assistant still shows its answer or confirmation on-screen. The browser needs
user interaction to unlock audio, so enable listening from a deliberate click.

## Optional: start the helper with the Pi user session

After testing it interactively, create `~/.config/systemd/user/homeboard-wake.service`
with these contents (add the verified `--device` and `--rate` to ExecStart if
needed):

```ini
[Unit]
Description=Homeboard local wake helper

[Service]
ExecStart=%h/homeboardtouch-wake/.wake-venv/bin/python %h/homeboardtouch-wake/pi/wake_agent.py --origin https://homeboard.example
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

Stop the interactive helper first, then:

```bash
systemctl --user daemon-reload
systemctl --user enable --now homeboard-wake
journalctl --user -u homeboard-wake -n 30
```

The service waits without capturing until you enable a browser session. To stop
it: `systemctl --user disable --now homeboard-wake`.

## Testing checklist

- Send a typed timer command and a typed question in the normal assistant.
- Test spoken response while the Pi's speaker is connected.
- Enable wake listening, say the phrase, then try a timer, adding milk to
  groceries, showing the weather radar, and a question.
- Disable and verify the indicator goes away; the helper releases its microphone.
- Reload or close the tab and confirm the microphone stops within the lease timeout.
- If the helper reports offline, check the origin, pairing key, helper terminal,
  and browser local-network permission. If manual capture works but wake misses,
  double-check the selected PortAudio input, its sample rate, and wake threshold.
