"""Conservative normalization of OCR readings for supported Vietnamese plates."""

import re
from typing import Optional


class PlatePostprocessor:
    """Format observed characters; repair only an unambiguous OCR confusion."""

    MIN_CORRECTION_CONFIDENCE = 0.75
    CHAR_TO_DIGIT = {'O': '0', 'I': '1', 'B': '8', 'A': '4'}
    DIGIT_TO_CHAR = {'0': 'O', '1': 'I', '8': 'B', '4': 'A'}
    SAFE_CHAR_TO_DIGIT = CHAR_TO_DIGIT
    SAFE_DIGIT_TO_CHAR = DIGIT_TO_CHAR

    # Phụ lục 02, Thông tư 51/2025/TT-BCA. Supporting evidence for
    # correcting the first two characters, never a rejection rule.
    REGISTRATION_PREFIXES_2025 = frozenset(
        "11 12 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 "
        "36 37 38 39 40 41 43 47 48 49 50 51 52 53 54 55 56 57 58 59 60 61 62 63 "
        "64 65 66 67 68 69 70 71 72 73 74 75 76 77 78 79 80 81 82 83 84 85 "
        "86 88 89 90 92 93 94 95 97 98 99".split()
    )
    # Scope requested by the project; this is not a comprehensive military registry.
    MILITARY_PREFIXES = frozenset({'TM', 'TH', 'QA', 'QP'})
    MILITARY = re.compile(r"([A-Z]{2})([0-9]{5})\Z")

    @classmethod
    def is_known_registration_prefix(cls, text: str) -> bool:
        return cls.clean_text(text)[:2] in cls.REGISTRATION_PREFIXES_2025

    @staticmethod
    def clean_text(raw_text: str) -> str:
        """Remove separators while preserving the observed letters and digits."""
        if not raw_text:
            return ""
        return re.sub(r'[^A-Z0-9]', '', raw_text.upper().replace('Đ', 'D'))

    @classmethod
    def _parts(cls, text: str, lines=None):
        """Return (head, serial) for an observed supported structure."""
        military = cls.MILITARY.fullmatch(text)
        if military and military[1] in cls.MILITARY_PREFIXES:
            head, serial = military.groups()
            if lines is None or lines == [head, serial]:
                return head, serial

        if not re.match(r'[0-9]{2}', text):
            return None
        # Try the split supported by row evidence first. Without row evidence,
        # 3+5 is the usual eight-character reading, except a two-letter series.
        boundaries = [len(lines[0])] if lines is not None else (
            [4, 3] if len(text) == 8 and text[3:4].isalpha() else
            [3, 4] if len(text) == 8 else
            [3] if len(text) == 7 else
            [4] if len(text) == 9 else
            [5] if len(text) == 10 else []
        )
        for boundary in boundaries:
            head, serial = text[:boundary], text[boundary:]
            if lines is not None and lines != [head, serial]:
                continue
            if len(serial) not in (4, 5) or not serial.isdigit():
                continue
            series = head[2:]
            if (re.fullmatch(r'[A-Z]', series)
                    or re.fullmatch(r'[A-Z][0-9]', series)
                    or re.fullmatch(r'[A-Z]{2}', series)
                    or re.fullmatch(r'MD[0-9]', series)):
                return head, serial
        return None

    @classmethod
    def _correct(cls, text: str, lines):
        """Apply one confusion edit only if it gives one valid interpretation."""
        candidates = set()
        for index, char in enumerate(text):
            replacement = cls.CHAR_TO_DIGIT.get(char) or cls.DIGIT_TO_CHAR.get(char)
            if replacement is None:
                continue
            candidate = text[:index] + replacement + text[index + 1:]
            if index < 2 and not cls.is_known_registration_prefix(candidate):
                continue
            candidate_lines = None
            if lines is not None:
                boundary = len(lines[0])
                candidate_lines = [candidate[:boundary], candidate[boundary:]]
            if cls._parts(candidate, candidate_lines):
                candidates.add(candidate)
        return next(iter(candidates)) if len(candidates) == 1 else text

    @classmethod
    def format_vietnamese_plate(cls, cleaned_text: str,
                                plate_type: Optional[str] = None,
                                text_lines=None,
                                confidence: Optional[float] = None) -> str:
        """Format a supported reading without inventing or removing characters."""
        text = cls.clean_text(cleaned_text)
        lines = None
        if text_lines and len(text_lines) > 1:
            lines = [cls.clean_text(line) for line in text_lines]
            if len(lines) != 2 or ''.join(lines) != text:
                return ""
        if cls._parts(text, lines) is None and (confidence is not None
                and confidence >= cls.MIN_CORRECTION_CONFIDENCE
                and len(text) in (7, 8, 9, 10)):
            text = cls._correct(text, lines)
            if lines is not None:
                boundary = len(lines[0])
                lines = [text[:boundary], text[boundary:]]

        parts = cls._parts(text, lines)
        if parts is None:
            return "" if lines is not None else text
        head, serial = parts
        suffix = serial[:3] + '.' + serial[3:] if len(serial) == 5 else serial
        if head in cls.MILITARY_PREFIXES and text.startswith(head):
            return f"{head}-{suffix}"
        if len(head) == 5:  # MD electric motorcycle
            return f"{head[:2]}-{head[2:]} {suffix}"
        if lines is not None or plate_type == 'two_line' or (len(head) == 4 and head[3].isdigit()):
            if len(head) == 3 and lines is not None:
                return f"{head} {suffix}"
            return f"{head[:2]}-{head[2:]} {suffix}"
        return f"{head}-{suffix}"

    @classmethod
    def validate_plate(cls, plate_number: str) -> bool:
        """Validate structure without rejecting unknown province prefixes."""
        if not plate_number:
            return False
        displayed = plate_number.strip().upper().replace('Đ', 'D')
        clean = cls.clean_text(displayed)
        if cls._parts(clean) is None:
            return False
        if re.search(r'[^A-Z0-9]', displayed):
            formats = {
                cls.format_vietnamese_plate(clean),
                cls.format_vietnamese_plate(clean, 'two_line'),
            }
            if len(clean) == 8:
                formats.add(cls.format_vietnamese_plate(clean, 'two_line', [clean[:3], clean[3:]]))
                formats.add(cls.format_vietnamese_plate(clean, 'two_line', [clean[:4], clean[4:]]))
            return displayed in formats
        return True
