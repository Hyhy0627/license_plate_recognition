"""Uploaded video remains seekable and private while its job is available."""

import io
import time
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from src.db.migrations import initialize_database
from src.services import video_jobs
from src.api.auth import get_current_user
from src.db.models import User, VideoJob


def test_video_media_range_and_owner_isolation(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'jobs.db').as_posix()}")
    initialize_database(engine)
    monkeypatch.setattr(video_jobs, "SessionLocal", sessionmaker(bind=engine))
    payload = b"0123456789" * 100
    app.dependency_overrides[get_current_user] = lambda: User(id=41)
    client = TestClient(app)
    job_id = None
    try:
        with patch.object(video_jobs, "UPLOAD_DIR", tmp_path), \
             patch.object(video_jobs, "process_video", return_value={"frames": [], "tracks": [], "ninerouter": {"attempts": 0}}) as process, \
             patch.object(video_jobs, "get_detector", return_value=None), \
             patch.object(video_jobs, "get_ocr_engine", return_value=None):
            response = client.post("/api/video-tracking/jobs", files={"file": ("clip.mp4", io.BytesIO(payload), "video/mp4")})
            assert response.status_code == 202
            job_id = response.json()["id"]
            for _ in range(100):
                if client.get(f"/api/video-tracking/jobs/{job_id}").json()["status"] == "completed":
                    break
                time.sleep(0.01)
            assert process.call_args.kwargs["mode"] == "fast"
            assert process.call_args.kwargs["use_remote_ocr"] is False
            assert process.call_args.kwargs["cloud_vision"] is None
            media = client.get(f"/api/video-tracking/jobs/{job_id}/media", headers={"Range": "bytes=10-19"})
            assert media.headers["accept-ranges"] == "bytes"
            assert media.status_code == 206
            assert media.content == payload[10:20]
            assert media.headers["content-range"] == f"bytes 10-19/{len(payload)}"
            assert media.headers["cache-control"] == "no-store"
            assert (tmp_path / f"{job_id}.mp4").is_file()

            # Read from disk using a newly opened database connection.
            engine.dispose()
            assert client.get(f"/api/video-tracking/jobs/{job_id}").json()["result"]["tracks"] == []
            url = f"/api/video-tracking/jobs/{job_id}/media"
            assert client.get(url).content == payload
            assert client.get(url, headers={"Range": "bytes=-4"}).content == payload[-4:]
            assert client.get(url, headers={"Range": "bytes=1000-"}).status_code == 416

            app.dependency_overrides[get_current_user] = lambda: User(id=42)
            assert client.get(f"/api/video-tracking/jobs/{job_id}/media").status_code == 404
            app.dependency_overrides.clear()
            assert client.get(f"/api/video-tracking/jobs/{job_id}/media").status_code == 401
    finally:
        app.dependency_overrides.clear()
        client.close()
        engine.dispose()


def test_interrupted_worker_releases_queue_slot(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'restart.db').as_posix()}")
    initialize_database(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(video_jobs, "SessionLocal", sessions)
    monkeypatch.setattr(video_jobs, "UPLOAD_DIR", tmp_path)
    with sessions.begin() as db:
        for job_id in ("stopped", "live"):
            db.add(VideoJob(id=job_id, filename="video.mp4", owner_id=41, status="running", progress=45))
    owner = User(id=41)
    try:
        with video_jobs._job_lock("live"):
            video_jobs._reserve_job("next", owner.id, "next.mp4", "fast")
            assert video_jobs.get_video_job("live", owner)["status"] == "running"
            interrupted = video_jobs.get_video_job("stopped", owner)
            assert interrupted["status"] == "failed" and interrupted["progress"] == 45
    finally:
        engine.dispose()


@pytest.mark.parametrize("mode", ["detailed", "combined"])
def test_video_job_injects_cloud_and_timeout_for_detailed_processing(tmp_path, monkeypatch, mode):
    bind = Mock()
    process = Mock(return_value={"frames": [], "tracks": [], "ninerouter": {"attempts": 0}})
    lease = Mock()
    monkeypatch.setattr(video_jobs, "_set_job", Mock())
    monkeypatch.setattr(video_jobs, "get_detector", Mock())
    monkeypatch.setattr(video_jobs, "get_ocr_engine", lambda: SimpleNamespace(engine_type="hybrid"))
    monkeypatch.setattr(video_jobs, "GeminiVisionClient", bind)
    monkeypatch.setattr(video_jobs, "process_video", process)
    monkeypatch.setattr(video_jobs.settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(video_jobs.settings, "GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(video_jobs.settings, "VIDEO_GEMINI_TIMEOUT", 7.5)

    storage = SimpleNamespace(video_file=Mock(return_value=nullcontext(tmp_path / "clip.mp4")))
    video_jobs._run_job("job", "clip.mp4", mode, lease, storage)

    storage.video_file.assert_called_once_with("clip.mp4")
    bind.assert_called_once_with(api_key="test-key", model="gemini-test")
    assert process.call_args.kwargs["cloud_vision"] is bind.return_value
    assert process.call_args.kwargs["remote_ocr_timeout"] == 7.5
    assert process.call_args.kwargs["use_remote_ocr"] is True
    assert process.call_args.kwargs["prefer_remote_ocr"] is True
    lease.release.assert_called_once()
