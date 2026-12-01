"""Boundary behavior for the inference sliding windows."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from src.core.exceptions import RateLimitExceededException
from src.services import inference_rate_limit as limits


def _local_limiter(monkeypatch, clock):
    monkeypatch.setattr(limits.settings, "REDIS_URL", "")
    monkeypatch.setattr(limits, "monotonic", lambda: clock[0])
    return limits.InferenceRateLimiter()


def test_image_limit_expires_on_sliding_window_boundary(monkeypatch):
    clock = [1000.0]
    limiter = _local_limiter(monkeypatch, clock)
    for _ in range(20):
        limiter.check("image", 17)
    with pytest.raises(RateLimitExceededException) as error:
        limiter.check("image", 17)
    assert error.value.retry_after == 60
    clock[0] += 59.99
    with pytest.raises(RateLimitExceededException):
        limiter.check("image", 17)
    clock[0] += 0.01
    limiter.check("image", 17)
    limiter.check("image", 18)


def test_video_window_is_independent_and_thread_safe(monkeypatch):
    clock = [500.0]
    limiter = _local_limiter(monkeypatch, clock)

    def admitted(_):
        try:
            limiter.check("video", 21)
            return True
        except RateLimitExceededException:
            return False

    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(pool.map(admitted, range(20))) == 3
    limiter.check("image", 21)
    limiter.check("video", 22)
    clock[0] += 300
    limiter.check("video", 21)
