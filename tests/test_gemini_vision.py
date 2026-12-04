"""Direct Gemini video OCR request and response contract."""

from unittest.mock import Mock

import numpy as np

from src.infrastructure.gemini_vision import GeminiVisionClient


def test_gemini_reads_plate_with_inline_image_and_api_key():
    client = GeminiVisionClient(api_key="test-key", model="gemini-3.8-flash")
    response = Mock(status_code=200)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text":
        '{"raw_text":"30A-123.45","text_lines":["30A12345"],"plate_type":"one_line","confidence":0.9}'
    }]}}]}
    client._thread.session = Mock(post=Mock(return_value=response))

    result = client.recognize_plate(np.zeros((40, 100, 3), dtype=np.uint8), timeout=3)

    assert result["raw_text"] == "30A12345"
    args, kwargs = client.session.post.call_args
    assert args[0].endswith("/gemini-3.8-flash:generateContent")
    assert kwargs["headers"]["x-goog-api-key"] == "test-key"
    assert kwargs["json"]["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/jpeg"
    assert kwargs["timeout"] == 3


def test_gemini_requires_key_and_returns_error_without_calling_api():
    client = GeminiVisionClient(api_key="", model="gemini-3.8-flash")
    assert client.recognize_plate(np.zeros((10, 10, 3), dtype=np.uint8))["error"] == "offline"


def test_gemini_locates_plate_in_vehicle_crop():
    client = GeminiVisionClient(api_key="test-key", model="gemini-3.8-flash")
    response = Mock(status_code=200)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text":
        '{"raw_text":"30A12345","plate_type":"one_line","confidence":0.8,'
        '"bbox_normalized":[250,100,750,900]}'
    }]}}]}
    client._thread.session = Mock(post=Mock(return_value=response))

    result = client.detect_and_recognize_plate(np.zeros((100, 200, 3), dtype=np.uint8))

    assert result["bbox"] == [20, 25, 180, 75]


def test_gemini_empty_json_array_means_no_plate():
    client = GeminiVisionClient(api_key="test-key", model="gemini-3.5-flash-lite")
    response = Mock(status_code=200)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}
    client._thread.session = Mock(post=Mock(return_value=response))

    result = client.detect_and_recognize_plate(np.zeros((30, 80, 3), dtype=np.uint8))

    assert result["raw_text"] == ""
    assert result["bbox"] is None
