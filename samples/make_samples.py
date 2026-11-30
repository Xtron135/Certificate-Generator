"""Generate the sample certificate templates and participant data shipped with Certificate Studio.

All names and ID numbers are fictional.

python samples/make_samples.py
"""
from __future__ import annotations

import csv
import io
import math
import random
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "fonts"

NAVY = (0.09, 0.16, 0.32)
GOLD = (0.78, 0.62, 0.25)
GREY = (0.3, 0.3, 0.35)


def logo_png() -> bytes:
    s = 400
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([10, 10, s - 10, s - 10], fill=(23, 41, 82, 255))
    d.ellipse([40, 40, s - 40, s - 40], outline=(199, 158, 64, 255), width=12)
    for i in range(12):
        a = i * math.pi / 6
        x, y = s / 2 + 120 * math.cos(a), s / 2 + 120 * math.sin(a)
        d.ellipse([x - 10, y - 10, x + 10, y + 10], fill=(199, 158, 64, 255))
    try:
        f = ImageFont.truetype(str(FONTS / "Cinzel-Bold.ttf"), 120)
    except Exception:
        f = ImageFont.load_default()
    d.text((s / 2, s / 2), "LA", fill=(255, 255, 255, 255), font=f, anchor="mm")
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def signature_png(seed: int) -> bytes:
    random.seed(seed)
    im = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pts = []
    x = 40
    for i in range(60):
        x += random.randint(5, 12)
        y = 100 + 50 * math.sin(i / 3.0 + seed) * random.uniform(0.6, 1.1)
        pts.append((x, y))
    d.line(pts, fill=(20, 30, 90, 255), width=6, joint="curve")
    d.line([(60, 150), (x, 130)], fill=(20, 30, 90, 255), width=4)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def draw_frame(page: fitz.Page) -> None:
    r = page.rect
    page.draw_rect(r, color=None, fill=(0.99, 0.98, 0.95))
    page.draw_rect(r + (18, 18, -18, -18), color=NAVY, width=6)
    page.draw_rect(r + (30, 30, -30, -30), color=GOLD, width=1.5)
    # corner ornaments
    for cx, cy in ((30, 30), (r.width - 30, 30), (30, r.height - 30), (r.width - 30, r.height - 30)):
        sh = page.new_shape()
        sh.draw_circle((cx, cy), 14)
        sh.finish(color=GOLD, fill=NAVY, width=2)
        sh.draw_circle((cx, cy), 5)
        sh.finish(color=None, fill=GOLD)
        sh.commit()
    # top band
    sh = page.new_shape()
    sh.draw_polyline([(r.width / 2 - 160, 30), (r.width / 2 + 160, 30), (r.width / 2 + 140, 46), (r.width / 2 - 140, 46), (r.width / 2 - 160, 30)])
    sh.finish(color=None, fill=GOLD)
    sh.commit()


def centered(page, y, text, fontname, size, color, fontfile=None):
    f = fitz.Font(fontfile=fontfile) if fontfile else fitz.Font(fontname)
    w = f.text_length(text, size)
    page.insert_text(((page.rect.width - w) / 2, y), text, fontsize=size, fontname=fontname, fontfile=fontfile, color=color)


def make_template(path: Path, name_mode: str) -> None:
    doc = fitz.open()
    W, H = fitz.paper_size("a4-l")
    cinzel = str(FONTS / "Cinzel-Bold.ttf")
    play = str(FONTS / "PlayfairDisplay-Regular.ttf")
    playb = str(FONTS / "PlayfairDisplay-Bold.ttf")
    mont = str(FONTS / "Montserrat-Regular.ttf")
    montb = str(FONTS / "Montserrat-Bold.ttf")
    vibes = str(FONTS / "GreatVibes-Regular.ttf")

    # ------------------------------------------------------------- front
    p = doc.new_page(width=W, height=H)
    draw_frame(p)
    p.insert_image(fitz.Rect(W / 2 - 40, 58, W / 2 + 40, 138), stream=logo_png())
    centered(p, 175, "CERTIFICATE", "cinzel", 44, NAVY, cinzel)
    centered(p, 202, "OF PARTICIPATION", "montb", 14, GOLD, montb)
    centered(p, 245, "This certificate is proudly presented to", "play", 15, GREY, play)
    if name_mode == "placeholder":
        centered(p, 300, "{NAME}", "playb", 30, NAVY, playb)
        centered(p, 328, "IC No: {IC_NUMBER}", "mont", 12, GREY, mont)
    elif name_mode == "sample":
        centered(p, 300, "Participant Name", "vibes", 40, NAVY, vibes)
    # name line
    p.draw_line((W / 2 - 200, 310), (W / 2 + 200, 310), color=GOLD, width=1)
    centered(p, 368, "for successfully completing the workshop", "play", 14, GREY, play)
    centered(p, 400, "Introduction to Robotics & IoT with Raspberry Pi", "playb", 20, NAVY, playb)
    centered(p, 425, "held on 12 March 2026 at Cytron Technologies, Penang", "mont", 11, GREY, mont)
    for i, (x, nm, role) in enumerate(((W * 0.27, "Dr. Aminah Yusof", "Programme Director"), (W * 0.73, "Chan Kok Leong", "Lead Trainer"))):
        p.insert_image(fitz.Rect(x - 70, 450, x + 70, 497), stream=signature_png(i + 3))
        p.draw_line((x - 90, 500), (x + 90, 500), color=GREY, width=0.8)
        f = fitz.Font(fontfile=montb)
        p.insert_text((x - f.text_length(nm, 11) / 2, 516), nm, fontsize=11, fontname="montb", fontfile=montb, color=NAVY)
        f2 = fitz.Font(fontfile=mont)
        p.insert_text((x - f2.text_length(role, 9) / 2, 530), role, fontsize=9, fontname="mont", fontfile=mont, color=GREY)
    centered(p, H - 42, "Learning Academy Sdn. Bhd. • www.example.com", "mont", 8, GREY, mont)

    # ------------------------------------------------------------- back
    b = doc.new_page(width=W, height=H)
    b.draw_rect(b.rect, color=None, fill=(1, 1, 1))
    b.draw_rect(b.rect + (18, 18, -18, -18), color=NAVY, width=2)
    centered(b, 80, "PROGRAMME SUMMARY", "cinzel", 22, NAVY, cinzel)
    items = ["Module 1 – Raspberry Pi setup and Linux basics", "Module 2 – Sensors, GPIO and electronics safety",
             "Module 3 – Building a line-following robot", "Module 4 – IoT dashboards and cloud data",
             "Module 5 – Final project and presentation"]
    y = 130
    for it in items:
        b.insert_text((120, y), "•  " + it, fontsize=13, fontname="play", fontfile=play, color=GREY)
        y += 28
    b.insert_text((120, y + 20), "Total duration: 16 hours (2 days)", fontsize=12, fontname="montb", fontfile=montb, color=NAVY)
    b.insert_text((120, H - 80), "Certificate No: {CERTIFICATE_NUMBER}" if name_mode == "placeholder" else "Certificate No:",
                  fontsize=11, fontname="mont", fontfile=mont, color=GREY)
    doc.set_metadata({"title": "Sample certificate template", "creator": "Certificate Studio samples"})
    doc.subset_fonts()
    doc.save(path, garbage=3, deflate=True)


def make_scanned(src: Path, dst: Path) -> None:
    doc = fitz.open(src)
    out = fitz.open()
    for p in doc:
        pix = p.get_pixmap(dpi=150)
        np_ = out.new_page(width=p.rect.width, height=p.rect.height)
        np_.insert_image(np_.rect, stream=pix.tobytes("jpeg"))
    out.save(dst, garbage=3, deflate=True)


PEOPLE = [
    ("Ahmad bin Ali", "010203045678"), ("Nur Aisyah binti Ahmad", "990101011234"), ("Lim Wei Ming", "980512-07-5531"),
    ("Priya a/p Raman", "000815-10-2244"), ("Muhammad Hafiz bin Abdullah", "970303-14-1189"), ("Tan Mei Ling", "020730081122"),
    ("Farah Nabila binti Zulkifli", "850101-14-5678"), ("Daniel O'Connor", "A12345678"), ("Kavitha Subramaniam", "991231-12-3456"),
    ("Wong Jia Hui", "011111-07-0001"),
]


def make_data() -> None:
    with open(HERE / "sample_participants.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["No.", "Full Name", "MyKad / Passport", "Email", "Company"])
        for i, (n, ic) in enumerate(PEOPLE, 1):
            w.writerow([i, n, ic, n.split()[0].lower() + "@example.com", "Example Sdn Bhd"])
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Attendees"
        ws.append(["Participant", "IC Number", "Department"])
        for n, ic in PEOPLE:
            ws.append([n, ic, "Engineering"])
        ws2 = wb.create_sheet("Notes")
        ws2.append(["This sheet is ignored"])
        wb.save(HERE / "sample_participants.xlsx")
    except ImportError:
        pass
    lines = [
        "Participants for Robotics Workshop:",
        "1. Ahmad bin Ali (010203045678)",
        "2. Nur Aisyah binti Ahmad, 990101011234",
        "3. Lim Wei Ming - 980512075531",
        "Priya a/p Raman: 000815102244",
        "Muhammad Hafiz bin Abdullah",
        "(970303141189)",
        "Tan Mei Ling:",
        "020730081122",
        "Farah Nabila binti Zulkifli",
        "850101145678",
        "[10:32 AM, 1/3/2026] Organiser: Daniel O'Connor A12345678",
        "Kavitha Subramaniam\t991231123456",
        "• Wong Jia Hui 011111070001",
        "Missing Id Person",
    ]
    (HERE / "sample_participants.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    make_template(HERE / "sample_certificate.pdf", "placeholder")
    make_template(HERE / "sample_certificate_blank_name.pdf", "blank")
    make_template(HERE / "sample_certificate_sample_name.pdf", "sample")
    make_scanned(HERE / "sample_certificate_blank_name.pdf", HERE / "sample_certificate_scanned.pdf")
    make_data()
    print("samples written to", HERE)
