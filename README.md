# YouTube Playlist Toolkit V2 (No API key)

A small Flask + HTML application for playlist metadata, duration totals, best-effort caption retrieval, and optional transcription of user-uploaded audio.

## Included

- Paste individual video URLs, video IDs, or multiple playlist URLs.
- Resolve up to 500 unique videos per run.
- Calculate total playlist duration from available metadata.
- Export video metadata to CSV or JSON.
- Request available caption tracks in batches and export TXT files in a ZIP or JSON.
- Optional local speech-to-text for audio/video files you upload, using faster-whisper.
- No YouTube Data API key is requested or stored.

## Important limitations and responsible use

- This is not an official YouTube product. Extraction depends on upstream site behavior and may stop working when YouTube changes its pages or access rules.
- Caption availability is not guaranteed. Some videos have no captions, captions may be restricted, or the platform may block automated requests.
- Use caption retrieval only for videos you own, have permission to process, or whose use is otherwise authorized. Respect copyright, privacy, YouTube's terms, and applicable law.
- The app does not bypass private-video access, login gates, DRM, paywalls, or other access controls.
- The audio transcription feature transcribes files you upload and are authorized to process. It does not download YouTube audio.
- A 500-video batch is a maximum processing limit, not a guarantee that 500 transcripts will be available. Requests are sequential and may take a long time.
- Do not expose this app publicly without adding authentication, rate limiting, HTTPS, monitoring, and storage controls.

## Run on Windows

1. Install Python 3.11 or newer from https://www.python.org/downloads/ and enable "Add Python to PATH".
2. Extract the ZIP file.
3. Open Command Prompt or PowerShell in the extracted `youtube_playlist_toolkit_v2` folder.
4. Create a virtual environment:

   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   ```

5. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

6. Start the app:

   ```powershell
   python app.py
   ```

7. Open http://127.0.0.1:5000 in your browser.

### Enable uploaded-audio transcription (optional)

Install FFmpeg and ensure `ffmpeg` is available on PATH:
- Windows: https://ffmpeg.org/download.html

Then, inside the activated virtual environment:

```powershell
pip install -r requirements-audio.txt
```

Restart the server. The first transcription may download the Whisper model. By default it uses the `small` model on CPU. You can choose another model by setting `WHISPER_MODEL=tiny`, `base`, `small`, or `medium` before starting the app. Larger models need more memory and time.

## Run on macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000.

Optional audio transcription:

```bash
# Install FFmpeg using your OS package manager, then:
pip install -r requirements-audio.txt
```

## Deploy online

The project includes a `Dockerfile` and `render.yaml` as a deployment starting point.

### Render (Docker)

1. Create a private Git repository and upload the project files.
2. Create a new Web Service in Render and connect the repository.
3. Select Docker as the runtime.
4. Deploy. Render will provide an HTTPS URL.
5. Keep the service private or add authentication before sharing it.

`render.yaml` can be used as a Blueprint starting point. Free hosting plans may sleep, restart, or impose CPU/memory/time limits. Large 500-video jobs and Whisper models may exceed low-cost hosting limits. For serious use, choose a paid instance with sufficient RAM/CPU and add a background job queue.

### Other hosting

Any host that supports Python 3.11+, Flask, outbound HTTPS requests, and long-running requests can run the app. For production, use Gunicorn:

```bash
gunicorn --workers 2 --threads 4 --timeout 1800 app:app
```

Do not use Flask's development server for public production traffic.

## API endpoints

- `GET /api/health` — health check.
- `POST /api/resolve` — JSON `{ "inputs": ["playlist URL", "video URL"], "limit": 500 }`.
- `POST /api/transcripts` — JSON `{ "videoIds": ["11-character-id"], "language": "en" }`.
- `POST /api/export-zip` — JSON `{ "results": [...] }`, returns a ZIP.
- `POST /api/transcribe-upload` — multipart form with `audio` file and optional `language`; requires optional audio dependencies.

## Troubleshooting

- **Backend not reachable:** start `python app.py`, then reload the page.
- **No videos found:** check the URL, playlist visibility, and whether the video/playlist is accessible without signing in.
- **Captions unavailable:** that video may not expose a caption track to the extractor. Try a different language or verify that you are authorized to access the captions.
- **HTTP 429 / blocked / bot check:** stop requests and try again later. Do not attempt to evade rate limits or access controls.
- **Audio transcription unavailable:** install `requirements-audio.txt` and FFmpeg, then restart.
- **Cloud deployment times out:** use a larger instance and move long jobs to a background worker/queue.

## Project layout

```text
youtube_playlist_toolkit_v2/
├── app.py
├── requirements.txt
├── requirements-audio.txt
├── Dockerfile
├── render.yaml
├── README.md
├── templates/
│   └── index.html
└── static/
```
