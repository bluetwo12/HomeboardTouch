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
Recipe JSON-LD can work via this same importer. See social link importing below.
No social video streams are downloaded. No remote recipe image is fetched;
upload a photo you have permission to use.

Requests accept only HTTP/HTTPS on standard ports, reject non-public DNS
addresses, pin the TCP address, revalidate redirects and cap downloaded HTML.
Site availability and metadata quality vary. Check the ingredients, steps,
servings and original source before saving.

## Share or paste a YouTube/social video link

Open Recipes → **Import link**, paste a video URL, and tap Read link. A supported
installed PWA browser can also register HomeboardTouch as a system share target:
share a video from the platform app, choose HomeboardTouch, and the recipe import
dialog opens with the link filled in after household sign-in. No network import
runs until you confirm. On devices that do not register web share targets, use
the copy-link/paste workflow. Install the PWA from the private HTTPS deployment;
existing installations may need a manifest refresh/reinstall. Actual Android/iOS
share registration depends on the browser and is not yet tested on a physical device.

YouTube supports regular watch links, shortened links, Shorts and live-video
links. Public Facebook video/Reel/share links, Instagram post/Reel links and TikTok
post/video links are also recognized. Share tracking parameters are removed. The importer:
- Reads accessible public title/description metadata, or the official YouTube Data
  API when configured. It does not sign in to social platforms or bypass access
  restrictions. Social platform metadata may be blocked or incomplete.
- Ranks likely recipe links above affiliate/shop links found in the description. Select a recipe webpage to import its
  structured ingredient and instruction data. Links are never fetched automatically.
- Lets you edit the description and paste captions/transcripts, then use your
  already-configured local AI to extract an editable recipe.
- Offers manual entry if the page is blocked or no usable recipe evidence exists.
  Both the original video link and linked recipe website can be retained.

### Optional YouTube Data API key (recommended)

In your Google Cloud project enable YouTube Data API v3, create a restricted API
key for that API, and store it in the private HomeboardTouch configuration:

    "recipe_import": { "youtube_api_key": "YOUR_RESTRICTED_API_KEY" }

Restart HomeboardTouch. The server uses the official videos.list endpoint
with the video's ID to retrieve the title, full accessible description and
channel name. The key is not sent to browsers or the local AI. The Google API has
its own quota and availability limits. Without a key, public page metadata is
attempted on a best-effort basis.

Official documentation:
- https://developers.google.com/youtube/data/reference/rest/v3/videos/list
- https://developers.google.com/youtube/data/reference/rest/v3/videos
- https://developers.google.com/youtube/data/reference/rest/v3/captions/download
- https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target

YouTube's official caption-download endpoint requires permission to edit the
video's captions, so this version does not automatically retrieve third-party
transcripts. When YouTube offers a transcript, copy the relevant recipe text
into the editor. An authorized uploaded video can still be processed with
FFmpeg and local AI. No video or audio is downloaded from a social link.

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
  If Ollama explicitly rejects the context size, retry with fewer, evenly spaced
  frames and retain the transcript. No server-wide context setting is changed.
- Processing stages are shown as the job runs. The Whisper transcript is available
  for reference in successful drafts and for editing/retrying as captions if
  the recipe extraction fails. Service errors identify Whisper versus Ollama.
- Ingredient-only or direction-only drafts are reviewable even without a title;
  supply a real title before saving. Missing steps or quantities are not invented.
- The AI produces a structured draft with uncertainty notes. Review it, add missing
  quantities/temperatures/steps and save when satisfied.

Uploads are temporary and deleted after background processing; results expire
after one hour and are lost on a server restart. One AI import runs at a time.
An abnormal server termination may leave a temporary upload until the OS
cleans its temporary directory. Reverse proxies must permit the upload limit.
No cloud API keys or paid AI services are required by this design. Uploaded
videos are not retained in the recipe library.

## Scan a recipe photo

Open Recipes → **Scan recipe photo** to take a photo or select an image. Printed
recipe cards, screenshots, cookbook pages and handwritten recipe/ingredient
lists are supported as input to your existing local Ollama vision model. Use a
clear JPEG, PNG or WebP (25 MiB maximum). The original photo is processed in
memory and normalized without metadata; it is not saved in the photo library.
Review the editable draft and fill any missing title, quantities or directions.
Use Groceries → **Scan shopping list** instead for an ordinary shopping list
that should go directly to groceries or Walmart review.

Current limitations: sample frames may miss brief text or actions; handwriting
and model output are not guaranteed accurate. Direct third-party social video
or caption retrieval, automatic recipe image downloads, multi-page photo import
and HEIC conversion are not implemented. Local model and live site behavior
need testing on the actual deployment.
