# Shared recipe library

Sign in to HomeboardTouch and choose **Recipes**. Add a recipe manually, import
a public website with structured Recipe JSON-LD, or import a video/captions with
an optional local AI service. Every import opens an editable draft; no import
saves itself. Recipe search includes ingredients, and favorites and categories
can filter the library. Add a local JPEG, PNG or WebP photo in the editor.
Servings scale recognized leading numeric quantities with common units; ranges,
ambiguous quantities and instructions remain unchanged. Check the cooking steps
off in the recipe detail view (checkmarks are per viewing session).

Recipe data lives in `recipes.sqlite3` and `recipe-photos/` inside the existing
persistent data directory. Include both in your private backup. Recipe photos
are normalized using the existing upload pipeline; removing a photo from a
recipe does not currently garbage-collect the stored image.

## Website importing

Paste the URL of an ordinary public recipe webpage. The importer reads its
structured Recipe metadata, retains the final source URL and does not attempt
to bypass logins, paywalls or anti-bot screens. A video page that publishes
Recipe JSON-LD can work via this same importer. It does not scrape Instagram,
TikTok, Facebook or YouTube video streams. No remote recipe image is fetched;
upload a photo you have permission to use.

Requests accept only HTTP/HTTPS on standard ports, reject non-public DNS
addresses, pin the TCP address, revalidate redirects and cap downloaded HTML.
Site availability and metadata quality vary. Check the ingredients, steps,
servings and original source before saving.

## Local video and caption extraction

This is optional. Manual entry and structured webpage importing do not require AI.
The Docker image includes FFmpeg. For a native install, make FFmpeg and FFprobe
available on PATH.

Set these values in the private `data/config.json` (or the existing native
config), then restart HomeboardTouch:

    "recipe_ai": {
      "ollama_url": "http://YOUR-LYOTON-LAN-IP:11434",
      "model": "YOUR-INSTALLED-VISION-MODEL",
      "asr_url": ""
    }

Use a locally installed Ollama vision model that accepts multiple images and
structured JSON responses. Start with a smaller quantized vision model on the
RTX 5060 Ti 16 GB, then adjust based on actual memory use and response quality.
Do not use a hosted/cloud model for this workflow. Keep the Ollama API and
optional speech service on a private network; do not forward their ports publicly.
Docker must be able to reach the configured host address.

Optional: configure `asr_url` to a **local** OpenAI-compatible speech-to-text
endpoint (e.g. a locally hosted Whisper-compatible service exposing
`/v1/audio/transcriptions`). The request uses multipart WAV audio and model
`whisper-1`; the local service must support that contract. Without this service,
video extraction uses sampled images only, and spoken details may be missing.
Pasted captions can be imported as text without a speech service.

On a phone or touch display choose **Import video or captions**:
- Upload a permitted MP4, MOV or WebM file (100 MiB / five minutes maximum).
- Or paste up to 20,000 characters of transcript/captions.
- Videos are sampled at eight points; optional local ASR transcribes audio.
- The AI produces a structured draft with uncertainty notes. Review it, add missing
  quantities/temperatures/steps and save when satisfied.

Uploads are temporary and deleted after background processing; results expire
after one hour and are lost on a server restart. One AI import runs at a time.
An abnormal server termination may leave a temporary upload until the OS
cleans its temporary directory. Reverse proxies must permit the upload limit.
No cloud API keys or paid AI services are required by this design. Uploaded
videos are not retained in the recipe library.

Current limitations: sample frames can miss very brief text or actions; model
output is not guaranteed accurate, particularly for speech without ASR. Direct
social-video URL downloading, OCR-specific processing, automatic recipe image
imports, advanced unit math, meal plans, and grocery lists are future features.
Local model and live website behavior need testing on the actual deployment.
