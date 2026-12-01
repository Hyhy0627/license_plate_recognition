"""Regression cases for conservative plate OCR postprocessing."""

from src.core.ocr.postprocessor import PlatePostprocessor as P


def test_one_confusion_only_with_full_length_and_confidence():
    assert P.format_vietnamese_plate("30A1234O", confidence=0.9) == "30A-123.40"
    assert P.format_vietnamese_plate("30A1234O", confidence=0.7) == "30A1234O"
    assert P.format_vietnamese_plate("3OA12345", confidence=0.9) == "30A-123.45"
    assert P.format_vietnamese_plate("3OA1234O", confidence=0.9) == "3OA1234O"
    assert P.format_vietnamese_plate("59G", confidence=0.99) == "59G"


def test_valid_raw_is_never_changed_by_confidence():
    for raw in ("30A12345", "29LD12345", "29MD112345", "TM12345"):
        result = P.format_vietnamese_plate(raw, confidence=0.99)
        assert P.clean_text(result) == raw
        assert P.validate_plate(result)


def test_electric_and_supported_military_formats():
    assert P.format_vietnamese_plate(
        "29MD112345", "two_line", ["29MD1", "12345"]
    ) == "29-MD1 123.45"
    assert P.format_vietnamese_plate("TM12345") == "TM-123.45"
    assert P.validate_plate("QA-123.45")
    assert not P.validate_plate("ZZ-123.45")


def test_prefix_list_does_not_reject_structurally_valid_special_registration():
    assert not P.is_known_registration_prefix("13A12345")
    assert P.validate_plate(P.format_vietnamese_plate("13A12345"))


def test_row_boundaries_are_evidence_not_edit_targets():
    assert P.format_vietnamese_plate(
        "54H45555", "two_line", ["54H", "45555"]
    ) == "54H 455.55"
    assert P.format_vietnamese_plate(
        "54H45555", "two_line", ["54H4", "5555"]
    ) == "54-H4 5555"
    assert P.format_vietnamese_plate(
        "54H45555", "two_line", ["54H4", "555"]
    ) == ""
