from __future__ import annotations

import io
import json
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file
from yt_dlp import YoutubeDL

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB upload limit

MAX_BATCH = 500
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def clean_error(exc: Exception) -> str:
    return str(exc).replace("\n", " ")[:500]


def ydl_options(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
        "noplaylist": False,
        "socket_timeout": 20,
        "retries": 1,
        "extractor_retries": 1,
        "skip_download": True,
    }
    if extra:
        opts.update(extra)
    return opts


def parse_video_id(value: str) -> str | None:
    value = value.strip()
    if VIDEO_ID_RE.fullmatch(value):
        return value
    # Accept standard watch, youtu.be, shorts, embed and live URLs.
    patterns = [
        r"(?:youtube\.com/watch\?.*?v=)([A-Za-z0-9_-]{11})",
        r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
        r"(?:youtube\.com/(?:shorts|embed|live)/)([A-Za-z0-9_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return match.group(1)
    return None


def is_playlist_url(value: str) -> bool:
    return "list=" in value and ("youtube.com" in value or "youtu.be" in value)


def normalize_entry(entry: dict[str, Any]) -> dict[str, Any] | None:
    video_id = entry.get("id")
    if not video_id:
        video_id = parse_video_id(entry.get("url") or entry.get("webpage_url") or "")
    if not video_id:
        return None
    return {
        "videoId": video_id,
        "title": entry.get("title") or "Untitled video",
        "duration": int(entry.get("duration") or 0),
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }


def resolve_one(source: str, remaining: int) -> list[dict[str, Any]]:
    video_id = parse_video_id(source)
    target = f"https://www.youtube.com/watch?v={video_id}" if video_id else source
    opts = ydl_options({
        "extract_flat": "in_playlist",
        "playlistend": max(1, remaining),
        "lazy_playlist": False,
    })
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False)
    if not info:
        return []
    entries = info.get("entries")
    if entries is None:
        item = normalize_entry(info)
        return [item] if item else []
    results = []
    for entry in entries:
        if not entry:
            continue
        item = normalize_entry(entry)
        if item:
            results.append(item)
        if len(results) >= remaining:
            break
    return results


def parse_vtt(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = []
    for line in raw.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line or line == "WEBVTT" or line.startswith(("NOTE", "STYLE", "REGION")):
            continue
        if "-->" in line or line.isdigit():
            continue
        # Remove common VTT tags and entity-escape artifacts.
        line = re.sub(r"<[^>]+>", "", line)
        line = line.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        line = re.sub(r"\s+", " ", line).strip()
        if line and (not lines or line != lines[-1]):
            lines.append(line)
    return "\n".join(lines)


def fetch_existing_captions(video_id: str, language: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="ytcaptions_") as tmp:
        outtmpl = str(Path(tmp) / "%(id)s.%(ext)s")
        opts = ydl_options({
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": [language, f"{language}-.*", "en"],
            "subtitlesformat": "vtt/best",
            "outtmpl": outtmpl,
            "overwrites": True,
        })
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
        title = (info or {}).get("title") or video_id
        files = list(Path(tmp).glob("*.vtt"))
        if not files:
            return {
                "videoId": video_id, "title": title, "status": "unavailable",
                "transcript": "", "message": "No accessible caption track was found."
            }
        # Prefer a file whose name contains the requested language.
        files.sort(key=lambda p: (0 if f".{language}" in p.name else 1, len(p.name)))
        transcript = parse_vtt(files[0])
        return {
            "videoId": video_id, "title": title,
            "language": language, "status": "ok" if transcript else "empty",
            "transcript": transcript,
            "message": "" if transcript else "Caption file was empty or unsupported."
        }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "maxVideos": MAX_BATCH})


@app.post("/api/resolve")
def resolve():
    data = request.get_json(silent=True) or {}
    sources = data.get("inputs") or []
    limit = min(MAX_BATCH, max(1, int(data.get("limit") or MAX_BATCH)))
    if not isinstance(sources, list) or not sources:
        return jsonify({"error": "Add at least one playlist URL or video URL."}), 400

    collected: list[dict[str, Any]] = []
    seen: set[str] = set()
    errors: list[str] = []
    for source in sources:
        if not isinstance(source, str) or not source.strip():
            continue
        try:
            entries = resolve_one(source.strip(), limit - len(collected))
            for entry in entries:
                if entry["videoId"] not in seen and len(collected) < limit:
                    seen.add(entry["videoId"])
                    collected.append(entry)
        except Exception as exc:
            errors.append(f"{source.strip()[:100]}: {clean_error(exc)}")
        if len(collected) >= limit:
            break
    return jsonify({"videos": collected, "count": len(collected), "limit": limit, "errors": errors})


@app.post("/api/transcripts")
def transcripts():
    data = request.get_json(silent=True) or {}
    ids = data.get("videoIds") or []
    language = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("language") or "en"))[:12] or "en"
    if not isinstance(ids, list) or not ids:
        return jsonify({"error": "No video IDs were supplied."}), 400
    ids = list(dict.fromkeys(str(x) for x in ids if VIDEO_ID_RE.fullmatch(str(x))))[:MAX_BATCH]
    results = []
    for index, video_id in enumerate(ids):
        try:
            results.append(fetch_existing_captions(video_id, language))
        except Exception as exc:
            results.append({
                "videoId": video_id, "status": "error", "transcript": "",
                "message": clean_error(exc)
            })
        # Be considerate of the upstream service; do not parallelize requests.
        if index < len(ids) - 1:
            time.sleep(0.35)
    return jsonify({"results": results, "count": len(results)})


@app.post("/api/transcribe-upload")
def transcribe_upload():
    audio = request.files.get("audio")
    if not audio or not audio.filename:
        return jsonify({"error": "Choose an audio file first."}), 400
    allowed = {".mp3", ".wav", ".m4a", ".mp4", ".webm", ".ogg", ".flac", ".aac"}
    suffix = Path(audio.filename).suffix.lower()
    if suffix not in allowed:
        return jsonify({"error": "Unsupported file type. Upload MP3, WAV, M4A, MP4, WEBM, OGG, FLAC or AAC."}), 400
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return jsonify({"error": "Local speech-to-text is not installed. Follow README: install requirements-audio.txt and FFmpeg."}), 501

    model_size = os.getenv("WHISPER_MODEL", "small")
    language = request.form.get("language", "").strip() or None
    with tempfile.TemporaryDirectory(prefix="yt_audio_") as tmp:
        path = Path(tmp) / ("upload" + suffix)
        audio.save(path)
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, info = model.transcribe(str(path), language=language, vad_filter=True)
        parts = [segment.text.strip() for segment in segments if segment.text.strip()]
        return jsonify({
            "status": "ok", "language": info.language,
            "transcript": "\n".join(parts), "model": model_size
        })


@app.post("/api/export-zip")
def export_zip():
    data = request.get_json(silent=True) or {}
    results = data.get("results") or []
    if not isinstance(results, list):
        return jsonify({"error": "Invalid results."}), 400
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, item in enumerate(results[:MAX_BATCH], start=1):
            video_id = re.sub(r"[^A-Za-z0-9_-]", "", str(item.get("videoId") or f"video-{index}"))
            title = re.sub(r"[^A-Za-z0-9_-]+", "_", str(item.get("title") or video_id))[:70]
            text = item.get("transcript") or item.get("message") or "No transcript available."
            archive.writestr(f"{index:03d}_{title}_{video_id}.txt", text)
        archive.writestr("results.json", json.dumps(results[:MAX_BATCH], ensure_ascii=False, indent=2))
    memory.seek(0)
    return send_file(memory, mimetype="application/zip", as_attachment=True, download_name="youtube_transcripts.zip")


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "Upload exceeds the 500 MB limit."}), 413


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
