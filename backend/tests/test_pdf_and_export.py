import io
import json
import shutil
import time
import zipfile

import pymupdf as fitz
import pytest
from PIL import Image

from app import export, ocr, pdf_engine, projects, qc
from app.participants import parse_text, validate
from app.render import Renderer
from app.util import UserError
from conftest import SAMPLES, make_project_from_pdf


def _sample(name="sample_certificate.pdf") -> bytes:
    return (SAMPLES / name).read_bytes()


def _participants(n=3):
    text = "\n".join(f"Person Number {i} {i:012d}" for i in range(1, n + 1))
    recs = validate(parse_text(text)["records"])
    for i, r in enumerate(recs):
        r["certNo"] = f"CERT-{i + 1:04d}"
    return recs


def _gen_pdf(pages=1, landscape=False, size=None, with_image=False, with_vector=False, text="Certificate of Attendance") -> bytes:
    doc = fitz.open()
    for i in range(pages):
        w, h = size or ((842, 595) if landscape else (595, 842))
        p = doc.new_page(width=w, height=h)
        p.insert_text((60, 100), f"{text} – page {i + 1}", fontsize=24)
        p.insert_text((60, 200), "This certificate is awarded to", fontsize=12)
        p.insert_text((60, 300), "for attending the course", fontsize=12)
        if with_image:
            im = Image.new("RGB", (120, 60), "navy")
            b = io.BytesIO()
            im.save(b, "PNG")
            p.insert_image(fitz.Rect(w - 160, 40, w - 40, 100), stream=b.getvalue())
        if with_vector:
            p.draw_rect(fitz.Rect(20, 20, w - 20, h - 20), color=(0.8, 0.6, 0.2), width=4)
            p.draw_line((100, 400), (300, 400), color=(0, 0, 0), width=1)
    return doc.tobytes()


# ----------------------------------------------------------------------------- opening
def test_rejects_non_pdf_and_corrupt():
    with pytest.raises(UserError):
        pdf_engine.open_pdf_bytes(b"hello world")
    with pytest.raises(UserError):
        pdf_engine.open_pdf_bytes(b"%PDF-1.7\n garbage garbage")


def test_rejects_password_protected():
    doc = fitz.open()
    doc.new_page().insert_text((50, 50), "secret")
    data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    with pytest.raises(UserError) as e:
        pdf_engine.open_pdf_bytes(data)
    assert "password" in e.value.message.lower()


@pytest.mark.parametrize("pages,landscape", [(1, False), (1, True), (2, True), (3, False)])
def test_page_info_and_template_build(pages, landscape):
    data = _gen_pdf(pages, landscape)
    doc = pdf_engine.open_pdf_bytes(data)
    info = pdf_engine.source_info(doc)
    assert len(info) == pages
    assert info[0]["orientation"] == ("landscape" if landscape else "portrait")
    p, d = make_project_from_pdf(data)
    assert len(p["template"]["pages"]) == pages


def test_custom_page_size_and_rotation():
    data = _gen_pdf(1, size=(400, 250))
    doc = pdf_engine.open_pdf_bytes(data)
    tpl = pdf_engine.build_template(doc, [{"source": 0, "rotation": 90}])
    assert (round(tpl[0].rect.width), round(tpl[0].rect.height)) == (250, 400)
    # baked rotation: text now runs vertically
    words = tpl[0].get_text("words")
    assert words and (words[0][3] - words[0][1]) > (words[0][2] - words[0][0])


def test_reorder_and_blank_pages():
    data = _gen_pdf(2)
    doc = pdf_engine.open_pdf_bytes(data)
    tpl = pdf_engine.build_template(doc, [{"source": 1}, {"source": 0}, {"blank": True, "width": 595, "height": 842}])
    assert tpl.page_count == 3
    assert "page 2" in tpl[0].get_text()
    assert tpl[2].get_text().strip() == ""


# ----------------------------------------------------------------------------- analysis
def test_analysis_placeholder_template():
    p, d = make_project_from_pdf(_sample())
    front = p["template"]["pages"][0]
    roles = {e["role"] for e in front["elements"]}
    assert {"title", "name", "id", "logo", "signature", "course", "date", "border"} <= roles
    name = next(e for e in front["elements"] if e["role"] == "name")
    assert name["text"] == "{NAME}" and name["detached"] and name["autoFit"]
    idf = next(e for e in front["elements"] if e["role"] == "id")
    assert idf["text"] == "IC No: {ID_NUMBER}"
    assert name["fontFamily"] == "Playfair Display" and name["bold"]
    back = p["template"]["pages"][1]
    assert any("{CERTIFICATE_NUMBER}" in (e.get("text") or "") for e in back["elements"])
    globals_ = {g["key"]: g["value"] for g in p["globals"]}
    assert "Robotics" in globals_.get("COURSE_NAME", "") and globals_.get("DATE") == "12 March 2026"


def test_analysis_blank_gap_name_detection():
    p, d = make_project_from_pdf(_sample("sample_certificate_blank_name.pdf"))
    front = p["template"]["pages"][0]
    name = next(e for e in front["elements"] if e["role"] == "name")
    assert name["origin"] is None and name["text"] == "{NAME}"
    # field sits between the anchor sentence (y≈245) and the course line (y≈368), above the drawn line at y=310
    assert 245 < name["y"] and name["y"] + name["height"] <= 310


def test_analysis_sample_name_text():
    p, d = make_project_from_pdf(_sample("sample_certificate_sample_name.pdf"))
    name = next(e for e in p["template"]["pages"][0]["elements"] if e["role"] == "name")
    assert name["text"] == "{NAME}" and name["origin"]["reason"].startswith("sample name")


def test_analysis_extracts_images_and_vectors():
    p, d = make_project_from_pdf(_gen_pdf(1, True, with_image=True, with_vector=True))
    els = p["template"]["pages"][0]["elements"]
    assert any(e["type"] == "image" for e in els)
    vec = [e for e in els if e["type"] == "vector"]
    assert vec and all(v["paths"] for v in vec)
    img = next(e for e in els if e["type"] == "image")
    assert (d / "assets" / f"{img['assetId']}.png").exists() or (d / "assets" / f"{img['assetId']}.jpg").exists()


def test_full_reconstruction_mode():
    p, d = make_project_from_pdf(_sample(), mode="full")
    front = p["template"]["pages"][0]
    assert front["background"]["type"] == "none"
    assert all(e["detached"] for e in front["elements"] if e.get("origin") and e["origin"].get("detachable", True))
    r = Renderer(d, p)
    doc = fitz.open()
    r.render_certificate(doc, _participants(1)[0], 0)
    text = doc[0].get_text()
    assert "CERTIFICATE" in text and "PERSON NUMBER 1" in text


def test_flattened_pdf_without_ocr_detects_regions():
    p, d = make_project_from_pdf(_sample("sample_certificate_scanned.pdf"), ocr=False)
    front = p["template"]["pages"][0]
    assert front["kind"] == "scanned"
    assert any(e["type"] == "image" and e["origin"]["method"] == "image-analysis" for e in front["elements"])


@pytest.mark.skipif(not ocr.available()[0], reason="Tesseract not installed")
def test_scanned_pdf_ocr():
    p, d = make_project_from_pdf(_sample("sample_certificate_scanned.pdf"), ocr=True)
    front = p["template"]["pages"][0]
    texts = " ".join(e.get("text", "") for e in front["elements"] if e["type"] == "text")
    assert "CERTIFICATE" in texts
    assert any(e["role"] == "name" for e in front["elements"])


# ----------------------------------------------------------------------------- background cleaning & rendering
def test_detached_text_removed_from_background():
    p, d = make_project_from_pdf(_sample())
    front = p["template"]["pages"][0]
    title = next(e for e in front["elements"] if e["role"] == "title")
    bg = pdf_engine.clean_background(d, 0, [])
    assert "CERTIFICATE" in bg[0].get_text()
    bg2 = pdf_engine.clean_background(d, 0, [title["origin"]["key"]])
    assert "CERTIFICATE" not in bg2[0].get_text()
    assert "OF PARTICIPATION" in bg2[0].get_text()      # neighbours untouched


def test_placeholders_not_left_in_output():
    p, d = make_project_from_pdf(_sample())
    p["participants"] = _participants(1)
    doc = fitz.open()
    Renderer(d, p).render_certificate(doc, p["participants"][0], 0)
    text = doc[0].get_text() + doc[1].get_text()
    assert "{NAME}" not in text and "{IC_NUMBER}" not in text and "{CERTIFICATE_NUMBER}" not in text
    assert "PERSON NUMBER 1" in text and "000000-00-0001" in text and "CERT-0001" in doc[1].get_text()


def test_participant_override_only_affects_one():
    p, d = make_project_from_pdf(_sample())
    parts = _participants(2)
    name = next(e for e in p["template"]["pages"][0]["elements"] if e["role"] == "name")
    parts[0]["overrides"] = {name["id"]: {"y": 100}}
    p["participants"] = parts
    r = Renderer(d, p)
    ys = []
    for i, part in enumerate(parts):
        doc = fitz.open()
        r.render_certificate(doc, part, i)
        hits = doc[0].search_for(part["name"])
        ys.append(hits[0].y0)
    assert ys[0] < 150 < ys[1]


def test_text_layout_matches_editor_algorithm():
    from app.textlayout import Measurer, layout_text
    from app import fonts
    fid, _ = fonts.resolve("Open Sans")
    m = Measurer(fonts.font_metrics(fid))
    el = {"width": 100, "height": 40, "fontSize": 20, "autoFit": True, "minFontSize": 6, "wrap": False, "align": "center"}
    lay = layout_text(el, "A VERY LONG PARTICIPANT NAME", m)
    assert lay.font_size < 20 and not lay.overflow
    assert lay.content_width <= 100.01


# ----------------------------------------------------------------------------- export
def _project_with(n):
    p, d = make_project_from_pdf(_sample())
    p["participants"] = _participants(n)
    return p, d


def _wait(job, timeout=120):
    t = time.time()
    while job.status in ("queued", "running"):
        time.sleep(0.05)
        assert time.time() - t < timeout
    return job


def test_single_pdf_page_pairing(tmp_path):
    p, d = _project_with(5)
    job = _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, list(range(5))))
    assert job.status == "done", job.error
    out = fitz.open(job.result["path"])
    assert out.page_count == 10
    for i in range(5):
        front, back = out[2 * i].get_text(), out[2 * i + 1].get_text()
        assert f"PERSON NUMBER {i + 1}" in front and "SUMMARY" in back
        assert f"CERT-{i + 1:04d}" in back      # back page belongs to the same participant
    assert out.metadata["creator"] == "Certificate Studio"


def test_zip_individual_files(tmp_path):
    p, d = _project_with(3)
    p["participants"][2]["name"] = p["participants"][1]["name"]
    p["participants"][2]["idNumber"] = p["participants"][1]["idNumber"]   # identical -> unique suffix
    job = _wait(export.start_job(d, p, {"mode": "zip", "outputDir": str(tmp_path), "filenamePattern": "{NAME}_{ID_NUMBER}"}, [0, 1, 2]))
    assert job.status == "done"
    z = zipfile.ZipFile(job.result["path"])
    names = sorted(z.namelist())
    assert names == ["PERSON_NUMBER_1_000000-00-0001.pdf", "PERSON_NUMBER_2_000000-00-0002.pdf", "PERSON_NUMBER_2_000000-00-0002_2.pdf"]
    for n in names:
        doc = fitz.open(stream=z.read(n), filetype="pdf")
        assert doc.page_count == 2                                  # front + back kept together
        assert n.split("_000000")[0].replace("_", " ") in doc[0].get_text()


def test_filename_sanitising():
    proj = {"globals": [], "participants": [{"name": 'A/B:C*D?"<>|', "idNumber": "1", "extra": {}}, {"name": "CON", "idNumber": "", "extra": {}}]}
    names = export.build_filenames(proj, [0, 1], "{NAME}_{ID_NUMBER}.pdf")
    assert names[0] == "A_B_C_D_1.pdf"
    assert names[1] == "_CON.pdf"


def test_missing_and_out_of_range_indices(tmp_path):
    p, d = _project_with(2)
    with pytest.raises(UserError):
        export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, [99])
    job = _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, [1, 99]))
    assert job.total == 1 and fitz.open(job.result["path"]).page_count == 2


def test_cancel_export(tmp_path):
    p, d = _project_with(150)
    job = export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, list(range(150)))
    time.sleep(0.2)
    job.cancel()
    _wait(job)
    assert job.status == "cancelled"
    assert not list(tmp_path.glob("*.pdf")) and not list(tmp_path.glob("*.part"))


def test_failed_record_is_reported_not_skipped(tmp_path):
    p, d = _project_with(3)
    img = next(e for e in p["template"]["pages"][0]["elements"] if e["type"] == "image")
    img["detached"] = True
    p["participants"][1]["overrides"] = {img["id"]: {"assetId": "missing123"}}
    job = _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, [0, 1, 2]))
    assert job.status == "done_with_errors"
    assert [f["index"] for f in job.failed] == [1]
    assert fitz.open(job.result["path"]).page_count == 4


def test_large_batch_500(tmp_path):
    p, d = _project_with(500)
    t = time.time()
    job = _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, list(range(500))), timeout=600)
    dt = time.time() - t
    assert job.status == "done" and job.result["pages"] == 1000
    size_mb = job.result["size"] / 1e6
    print(f"500 certificates in {dt:.1f}s, {size_mb:.1f} MB")
    assert size_mb < 60


def test_qc_flags_overflow_duplicates_and_missing():
    p, d = _project_with(3)
    p["participants"][0]["name"] = "A" * 140
    p["participants"][2]["idNumber"] = p["participants"][1]["idNumber"]
    p["participants"][1]["certNo"] = ""
    res = qc.run_qc(d, p)
    by = {r["index"]: {i["code"] for i in r["issues"]} for r in res["participants"]}
    assert "overflow" in by[0]
    assert "duplicate_id" in by[2]
    assert "missing_field" in by[1]
    assert res["summary"]["review"] >= 3


def test_verification_register(tmp_path):
    p, d = _project_with(2)
    _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path)}, [0, 1]))
    res = export.verify("CERT-0002")
    assert res and res[0]["name"] == "PERSON NUMBER 2" and res[0]["idMasked"].endswith("0002") and "*" in res[0]["idMasked"]


def test_retry_failed_via_api(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app, base_url="http://127.0.0.1")
    p, d = _project_with(3)
    img = next(e for e in p["template"]["pages"][0]["elements"] if e["type"] == "image")
    img["detached"] = True
    p["participants"][2]["overrides"] = {img["id"]: {"assetId": "gone"}}
    j = c.post(f"/api/projects/{p['id']}/export", json={"project": p, "settings": {"mode": "zip", "outputDir": str(tmp_path)}}).json()
    while j["status"] in ("queued", "running"):
        time.sleep(0.05)
        j = c.get(f"/api/jobs/{j['id']}").json()
    assert [f["index"] for f in j["failed"]] == [2]
    r = c.post(f"/api/jobs/{j['id']}/retry").json()
    assert r["total"] == 1


def test_page_size_conversion(tmp_path):
    p, d = _project_with(2)
    job = _wait(export.start_job(d, p, {"mode": "single", "outputDir": str(tmp_path), "pageSize": "Letter"}, [0, 1]))
    out = fitz.open(job.result["path"])
    assert (round(out[0].rect.width), round(out[0].rect.height)) == (792, 612)
    assert "PERSON NUMBER 2" in out[2].get_text()
