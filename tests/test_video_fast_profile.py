"""The web video job uses the measured local fast profile."""

from contextlib import nullcontext
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from fastapi import UploadFile

from src.api import video_routes
from src.config import settings
from src.services import video_jobs


def test_video_upload_route_selects_fast(monkeypatch):
    received = {}

    def create(file, filename, mode, user):
        received.update(file=file, filename=filename, mode=mode, user=user)
        return {"id": "job"}

    monkeypatch.setattr(video_routes.video_jobs, "create_video_job", create)
    user = SimpleNamespace(id="owner")
    upload = UploadFile(file=BytesIO(b"video"), filename="clip.mp4")

    assert video_routes.create_video_job(file=upload, user=user, request=None) == {"id": "job"}
    assert received == {"file": upload.file, "filename": "clip.mp4", "mode": "fast", "user": user}


def test_fast_job_skips_remote_ocr_even_with_gemini_key(monkeypatch):
    updates = []
    calls = []
    released = []
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(video_jobs, "get_detector", lambda: object())
    monkeypatch.setattr(video_jobs, "get_ocr_engine", lambda: object())
    monkeypatch.setattr(video_jobs, "GeminiVisionClient", lambda **_: calls.append("gemini"))
    monkeypatch.setattr(video_jobs, "_set_job", lambda _id, **kw: updates.append(kw))

    def process(*_args, **kw):
        calls.append(kw)
        return {"mode": kw["mode"], "frames": [], "tracks": [],
                "ninerouter": {"status": "skipped", "attempts": 0, "recognized": 0}}

    monkeypatch.setattr(video_jobs, "process_video", process)
    storage = SimpleNamespace(video_file=lambda _filename: nullcontext(Path("clip.mp4")))
    lease = SimpleNamespace(release=lambda: released.append(True))

    video_jobs._run_job("job", "clip.mp4", "fast", lease, storage)

    assert len(calls) == 1
    assert calls[0]["mode"] == "fast"
    assert calls[0]["use_remote_ocr"] is False
    assert calls[0]["prefer_remote_ocr"] is False
    assert calls[0]["cloud_vision"] is None
    result = json.loads(updates[-1]["result_json"])
    assert result["mode"] == "fast"
    assert result["gemini"]["status"] == "skipped"
    assert released == [True]
