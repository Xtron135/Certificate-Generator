import pymupdf as fitz

from app import fonts
from app.render import Renderer
from app.textlayout import Measurer, layout_text
from conftest import make_project_from_pdf, SAMPLES

PARA = ("By completing this workshop, this participant has demonstrated proficiency in understanding and utilizing "
        "the features of IRIV PiControl. Moreover, he/she is recognized for effectively imparting this knowledge to others.")


def _greedy_lines():
    f = fitz.Font(fontfile=str(SAMPLES.parent / "fonts" / "Lora-Regular.ttf"))
    lines, cur = [], ""
    for w in PARA.split(" "):
        cand = (cur + " " + w).strip()
        if f.text_length(cand, 12) > 340 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    return lines + [cur]


def _pdf(align):
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)
    font = str(SAMPLES.parent / "fonts" / "Lora-Regular.ttf")
    p.insert_font(fontname="lora", fontfile=font)
    p.insert_text((60, 80), "Certification", fontsize=18, fontname="lora", fontfile=font)
    f = fitz.Font(fontfile=font)
    lines, cur = [], ""
    for w in PARA.split(" "):                      # greedy wrap at 340 pt
        cand = (cur + " " + w).strip()
        if f.text_length(cand, 12) > 340 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    lines.append(cur)
    y = 110
    for i, ln in enumerate(lines):
        words = ln.split(" ")
        if align == fitz.TEXT_ALIGN_JUSTIFY and i < len(lines) - 1:
            gap = (340 - sum(f.text_length(w, 12) for w in words)) / (len(words) - 1)
            x = 60
            for w in words:                     # real typesetters place justified words individually
                p.insert_text((x, y), w, fontsize=12, fontname="lora", fontfile=font)
                x += f.text_length(w, 12) + gap
        else:
            p.insert_text((60, y), ln, fontsize=12, fontname="lora", fontfile=font)
        y += 16
    p.insert_text((60, 330), "This includes but is not limited to:", fontsize=12, fontname="lora", fontfile=font)
    return doc.tobytes()


def _para(proj):
    return next(e for e in proj["template"]["pages"][0]["elements"] if e["type"] == "text" and "proficiency" in e["text"])


def test_justified_paragraph_detected_and_reflowed():
    p, d = make_project_from_pdf(_pdf(fitz.TEXT_ALIGN_JUSTIFY))
    el = _para(p)
    assert el["align"] == "justify" and el["wrap"] and not el["autoFit"]
    assert "\n" not in el["text"] and el["text"].startswith("By completing")
    # same line breaks as the original PDF
    fid, _ = fonts.resolve(el["fontFamily"], el["bold"], el["italic"])
    lay = layout_text(el, el["text"], Measurer(fonts.font_metrics(fid)))
    assert [l.text for l in lay.lines] == _greedy_lines()
    assert all(l.gap > 0 for l in lay.lines[:-1]) and lay.lines[-1].gap == 0   # justified, last line ragged


def test_left_aligned_paragraph():
    p, d = make_project_from_pdf(_pdf(fitz.TEXT_ALIGN_LEFT))
    el = _para(p)
    assert el["align"] == "left" and el["wrap"] and "\n" not in el["text"]


def test_field_in_middle_of_paragraph_wraps_instead_of_shrinking():
    p, d = make_project_from_pdf(_pdf(fitz.TEXT_ALIGN_JUSTIFY))
    el = _para(p)
    el["detached"] = True
    el["text"] = ("In recognition of {NAME}'s successful completion of this workshop, he/she is hereby authorized "
                  "to conduct training sessions on IRIV PiControl.")
    pg = p["template"]["pages"][0]
    pg["background"]["removed"] = [el["origin"]["key"]]
    p["participants"] = [{"name": "MUHAMMAD HAFIZUDDIN BIN ABDULLAH SANI", "idNumber": "", "extra": {}, "certNo": "", "overrides": {}}]
    fid, _ = fonts.resolve(el["fontFamily"], el["bold"], el["italic"])
    lay = layout_text(el, el["text"].replace("{NAME}", p["participants"][0]["name"]), Measurer(fonts.font_metrics(fid)))
    assert lay.font_size == el["fontSize"]            # font size kept
    assert len(lay.lines) >= 3 and not lay.overflow  # wrapped onto new lines
    assert all(l.width <= el["width"] + 0.5 for l in lay.lines)
    doc = fitz.open()
    Renderer(d, p).render_certificate(doc, p["participants"][0], 0)
    spans = [s for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if "recognition" in s["text"]]
    assert spans and abs(spans[0]["size"] - el["fontSize"]) < 0.1
