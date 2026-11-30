import pymupdf as fitz
import pytest

from app.pdf_engine import cert_number_hint
from conftest import make_project_from_pdf, SAMPLES


def _pdf(lines):
    """lines: list of (x, y, text, size) or (x, y, text, size, fontname)."""
    doc = fitz.open()
    p = doc.new_page(width=842, height=595)
    p.insert_text((300, 120), "CERTIFICATE OF ATTENDANCE", fontsize=28)
    p.insert_text((330, 200), "This certificate is presented to", fontsize=14)
    p.insert_text((340, 250), "{NAME}", fontsize=24)
    for item in lines:
        x, y, text, size = item[:4]
        p.insert_text((x, y), text, fontsize=size, fontname=item[4] if len(item) > 4 else "helv")
    return doc.tobytes()


def _certno_elements(proj):
    return [e for e in proj["template"]["pages"][0]["elements"] if "{CERTIFICATE_NUMBER}" in (e.get("text") or "")]


@pytest.mark.parametrize("label", [
    "Certificate ID:", "Cert ID:", "Cert Number:", "Certificate Number:", "Certificate Registration Number:",
    "Cert Record Number:", "Cert. No.", "Serial No:", "Credential ID:", "No. Sijil:",
])
def test_label_with_sample_value(label):
    p, d = make_project_from_pdf(_pdf([(60, 540, f"{label} CERT-2026-0042", 10)]))
    els = _certno_elements(p)
    assert len(els) == 1
    assert els[0]["text"].startswith(label.rstrip()) and els[0]["text"].endswith("{CERTIFICATE_NUMBER}")
    assert p["_report"][0]["hasCertNo"]


def test_hint_from_sample_value():
    from app import pdf_engine, projects
    p, d = make_project_from_pdf(_pdf([(60, 540, "Certificate ID: CYT-2026-0042", 10)]), analyze=False)
    res = pdf_engine.analyze(d, use_ocr=False)
    assert res["certNumberHint"] == {"format": "CYT-2026-{SEQ}", "start": 42, "digits": 4, "sample": "CYT-2026-0042"}


def test_bare_label_creates_field_to_the_right():
    p, d = make_project_from_pdf(_pdf([(60, 540, "Certificate Registration Number:", 10)]))
    els = _certno_elements(p)
    assert len(els) == 1 and els[0]["origin"] is None
    label = next(e for e in p["template"]["pages"][0]["elements"] if e.get("text") == "Certificate Registration Number:")
    assert els[0]["x"] > label["x"] + 100 and abs(els[0]["y"] - label["y"]) < 1


def test_label_with_underscores():
    p, d = make_project_from_pdf(_pdf([(60, 540, "Cert ID: ______________", 10)]))
    els = _certno_elements(p)
    assert len(els) == 1
    label = next(e for e in p["template"]["pages"][0]["elements"] if (e.get("text") or "").startswith("Cert ID"))
    assert "_" not in label["text"] and label["detached"]


def test_value_in_separate_block_right_and_below():
    p, d = make_project_from_pdf(_pdf([(60, 540, "Certificate Number", 10, "hebo"), (200, 540, "XXXX-0001", 10)]))
    els = _certno_elements(p)
    assert len(els) == 1 and els[0]["origin"] and els[0]["text"] == "{CERTIFICATE_NUMBER}"
    p, d = make_project_from_pdf(_pdf([(640, 520, "Cert Record Number", 9), (640, 535, "REC/2026/001", 9)]))
    els = _certno_elements(p)
    assert len(els) == 1 and els[0]["origin"]


def test_sentences_and_other_ids_not_detected():
    p, d = make_project_from_pdf(_pdf([(60, 520, "Certificate of Participation in the national robotics programme", 10),
                                       (60, 540, "IC No: 900101-01-1234", 10)]))
    assert not _certno_elements(p)


def test_sample_blank_template_back_page():
    p, d = make_project_from_pdf((SAMPLES / "sample_certificate_blank_name.pdf").read_bytes())
    back = p["template"]["pages"][1]["elements"]
    assert any(e.get("text") == "{CERTIFICATE_NUMBER}" for e in back)


def test_hint_helper():
    assert cert_number_hint("CERT-XXXX")["format"] == "CERT-{SEQ}"
    assert cert_number_hint("no digits") is None
