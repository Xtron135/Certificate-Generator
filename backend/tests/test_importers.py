import io
import urllib.error

import openpyxl
import pytest

from app import importers
from app.participants import records_from_mapping, validate
from app.util import UserError


def _map_and_build(res, sheet=0):
    s = res["sheets"][sheet]
    recs = records_from_mapping(s["rows"], s["header"], s["mapping"], {"uppercase": True, "idFormat": "mykad"})
    return validate(recs)


def test_csv_utf8_bom_and_mapping():
    data = "﻿No.,Full Name,MyKad,Email\n1,Ahmad bin Ali,010203045678,a@x.com\n2,Siti Aminah,990101-01-1234,s@x.com\n".encode("utf-8")
    res = importers.read_csv(data)
    s = res["sheets"][0]
    assert s["header"][1] == "Full Name"
    assert s["mapping"]["1"] == "name" and s["mapping"]["2"] == "id" and s["mapping"]["3"] == "ignore"
    recs = _map_and_build(res)
    assert [(r["name"], r["idNumber"]) for r in recs] == [("AHMAD BIN ALI", "010203-04-5678"), ("SITI AMINAH", "990101-01-1234")]


@pytest.mark.parametrize("delim", [";", "\t"])
def test_csv_other_delimiters(delim):
    data = f"Name{delim}IC\nJohn Doe{delim}123456789012\nJane{delim}987654321098\n".encode()
    recs = _map_and_build(importers.read_csv(data))
    assert recs[0]["idNumber"] == "123456-78-9012" and len(recs) == 2


def test_csv_without_header_uses_content_detection():
    data = b"John Doe,123456789012\nJane Smith,987654321098\n"
    res = importers.read_csv(data)
    assert res["sheets"][0]["hasHeader"] is False
    recs = _map_and_build(res)
    assert recs[1]["name"] == "JANE SMITH"


def test_csv_cp1252_fallback():
    data = "Name,IC\nJosé Núñez,123456789012\n".encode("cp1252")
    recs = _map_and_build(importers.read_csv(data))
    assert recs[0]["name"] == "JOSÉ NÚÑEZ"


def _xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Attendees"
    ws.append(["Participant", "IC Number", "Company"])
    ws.append(["Ahmad bin Ali", 10203045678, "X"])          # numeric: leading zero lost
    c = ws.cell(row=3, column=2, value=10203045679)
    c.number_format = "000000000000"                         # zero-padded format -> recovered
    ws.cell(row=3, column=1, value="Siti")
    ws.append(["Tan Mei Ling", "020730081122", "Y"])
    wb.create_sheet("Other").append(["ignored"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_sheets_and_leading_zeros():
    res = importers.read_excel(_xlsx_bytes(), "list.xlsx")
    assert [s["name"] for s in res["sheets"]] == ["Attendees", "Other"]
    recs = _map_and_build(res)
    assert recs[0]["idNumber"] == "10203045678" and "possible_lost_leading_zero" in recs[0]["flags"]
    assert recs[1]["idNumber"] == "010203-04-5679"
    assert recs[2]["idNumber"] == "020730-08-1122"


def test_corrupted_excel():
    with pytest.raises(UserError):
        importers.read_excel(b"not an excel file", "x.xlsx")


def test_unsupported_type():
    with pytest.raises(UserError):
        importers.read_file("x.pdf", b"%PDF")


@pytest.mark.parametrize("url,expected", [
    ("https://docs.google.com/spreadsheets/d/ABC123_x/edit#gid=42", "https://docs.google.com/spreadsheets/d/ABC123_x/export?format=csv&gid=42"),
    ("https://docs.google.com/spreadsheets/d/ABC123/edit?usp=sharing", "https://docs.google.com/spreadsheets/d/ABC123/export?format=csv"),
    ("https://docs.google.com/spreadsheets/d/e/2PACX-1v/pubhtml", "https://docs.google.com/spreadsheets/d/e/2PACX-1v/pub?output=csv"),
])
def test_google_url_conversion(url, expected):
    assert importers.google_sheet_csv_url(url) == expected


def test_google_rejects_other_urls():
    with pytest.raises(UserError):
        importers.google_sheet_csv_url("https://example.com/file.csv")


class _Resp(io.BytesIO):
    def __init__(self, data, ctype):
        super().__init__(data)
        self.headers = {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_google_public_sheet():
    opener = lambda req, timeout: _Resp(b"Name,IC\nJohn Doe,123456789012\n", "text/csv")
    res = importers.fetch_google_sheet("https://docs.google.com/spreadsheets/d/ABC/edit", opener=opener)
    assert res["source"] == "google" and res["sheets"][0]["rowCount"] == 1


def test_google_private_sheet_html_login():
    opener = lambda req, timeout: _Resp(b"<!DOCTYPE html><html>Sign in</html>", "text/html")
    with pytest.raises(UserError) as e:
        importers.fetch_google_sheet("https://docs.google.com/spreadsheets/d/ABC/edit", opener=opener)
    assert "private" in e.value.message


def test_google_http_error():
    def opener(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
    with pytest.raises(UserError) as e:
        importers.fetch_google_sheet("https://docs.google.com/spreadsheets/d/ABC/edit", opener=opener)
    assert "private" in e.value.message
