"""Direct Google Gemini API client for video license plate reading."""

import base64
import json
import re
from threading import local

import cv2
import numpy as np
import requests


class GeminiVisionClient:
    API_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, *, api_key: str, model: str):
        self.api_key = api_key.strip()
        self.model = model.strip()
        self._thread = local()

    @property
    def session(self):
        if not hasattr(self._thread, "session"):
            self._thread.session = requests.Session()
        return self._thread.session

    def is_available(self) -> bool:
        return bool(self.api_key and self.model)

    def _read(self, image: np.ndarray, *, locate: bool, timeout: float | None) -> dict:
        empty = {"raw_text": "", "plate_type": "unknown", "confidence": 0.0}
        if locate:
            empty["bbox"] = None
        if not self.is_available():
            return {**empty, "error": "offline"}
        if image is None or image.size == 0:
            return empty

        height, width = image.shape[:2]
        max_dim = 720 if locate else 400
        if max(height, width) > max_dim:
            scale = max_dim / max(height, width)
            image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return empty

        prompt = (
            "Đọc biển số xe Việt Nam trong ảnh. Chỉ ghi ký tự nhìn thấy rõ; không đoán ký tự bị che. "
            "Trả JSON gồm raw_text (chữ số/chữ cái viết hoa, không dấu cách), "
            "text_lines (từng dòng từ trên xuống), plate_type (one_line hoặc two_line), "
            "confidence (0 đến 1). Nếu không đọc được thì raw_text rỗng."
        )
        if locate:
            prompt += (" Tìm đúng một biển số thuộc xe trong ảnh và thêm bbox_normalized "
                       "[ymin,xmin,ymax,xmax] theo thang 0 đến 1000; nếu không thấy biển thì để null.")
        payload = {
            "contents": [{"parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(encoded).decode("ascii")}},
            ]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
        }
        try:
            response = self.session.post(
                f"{self.API_URL}/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=payload, timeout=timeout or 10.0,
            )
            if response.status_code != 200:
                return {**empty, "error": "http_error"}
            parts = response.json()["candidates"][0]["content"]["parts"]
            content = "".join(part.get("text", "") for part in parts)
            data = json.loads(re.sub(r"\s*```$", "", re.sub(r"^```(?:json)?\s*", "", content.strip())))
            if isinstance(data, list):
                data = data[0] if len(data) == 1 and isinstance(data[0], dict) else {}
            if not isinstance(data, dict):
                data = {}
            raw = re.sub(r"[^A-Z0-9]", "", str(data.get("raw_text", "")).upper())
            result = {
                "raw_text": raw,
                "text_lines": data.get("text_lines") if isinstance(data.get("text_lines"), list) else [],
                "plate_type": data.get("plate_type") if data.get("plate_type") in {"one_line", "two_line"} else "unknown",
                "confidence": max(0.0, min(1.0, float(data.get("confidence", 0.0)))),
            }
            if locate:
                box = data.get("bbox_normalized")
                if isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in box):
                    ymin, xmin, ymax, xmax = box
                    result["bbox"] = [round(xmin * width / 1000), round(ymin * height / 1000),
                                      round(xmax * width / 1000), round(ymax * height / 1000)] if xmin < xmax and ymin < ymax else None
                else:
                    result["bbox"] = None
            return result
        except requests.exceptions.Timeout:
            return {**empty, "error": "timeout"}
        except requests.exceptions.ConnectionError:
            return {**empty, "error": "connection_error"}
        except requests.exceptions.RequestException:
            return {**empty, "error": "http_error"}
        except (ValueError, KeyError, IndexError, TypeError):
            return {**empty, "error": "invalid_response"}

    def recognize_plate(self, plate_img: np.ndarray, timeout: float | None = None) -> dict:
        return self._read(plate_img, locate=False, timeout=timeout)

    def detect_and_recognize_plate(self, image: np.ndarray, timeout: float | None = None) -> dict:
        return self._read(image, locate=True, timeout=timeout)
