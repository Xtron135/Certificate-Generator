import pytest

from app.participants import format_mykad, normalize_id, normalize_name, parse_text, validate, apply_custom_pattern


def names_ids(text, **opts):
    recs = validate(parse_text(text, opts)["records"], opts)
    return [(r["name"], r["idNumber"]) for r in recs]


@pytest.mark.parametrize("text", [
    "John Doe (123456789012)",             # A
    "John Doe, 123456789012",              # B
    "John Doe - 123456789012",             # C
    "John Doe: 123456789012",              # D
    "John Doe\n(123456789012)",            # E
    "John Doe:\n123456789012",             # F
    "John Doe\n123456789012",              # G
    "123456789012 John Doe",               # reversed order
    "1. John Doe 123456789012",            # numbered list
    "• John Doe\t123456789012",            # bullet + tab
    "  John   Doe   ,   123456789012  ",   # extra spaces
    "[10:32 AM, 1/2/2026] Ali: John Doe 123456789012",  # WhatsApp copy
])
def test_spec_formats(text):
    assert names_ids(text) == [("JOHN DOE", "123456-78-9012")]


def test_ascii_table():
    t = """+----------------------+--------------+
| Name                 | ID           |
+----------------------+--------------+
| John Doe             | 123456789012 |
| Jane Smith           | 987654321098 |
| Ahmad bin Ali        | 010203045678 |
+----------------------+--------------+"""
    assert names_ids(t) == [("JOHN DOE", "123456-78-9012"), ("JANE SMITH", "987654-32-1098"), ("AHMAD BIN ALI", "010203-04-5678")]


def test_markdown_table_id_first_column():
    t = "| IC | Nama |\n|:---|---:|\n| 123456789012 | John Doe |\n| 987654321098 | Jane Smith |"
    assert names_ids(t) == [("JOHN DOE", "123456-78-9012"), ("JANE SMITH", "987654-32-1098")]


def test_spreadsheet_paste_with_extra_columns():
    t = "Name\tIC\tEmail\nJohn Doe\t123456789012\tj@x.com\nJane Smith\t987654321098\tq@x.com"
    recs = parse_text(t)["records"]
    assert [(r["name"], r["idNumber"]) for r in recs] == [("JOHN DOE", "123456-78-9012"), ("JANE SMITH", "987654-32-1098")]
    assert recs[0]["extra"]["Email"] == "j@x.com"


def test_mixed_formats_and_header():
    t = "Participants for Robotics Workshop:\n1. Ahmad bin Ali (010203045678)\nNur Aisyah binti Ahmad\n990101011234\nLim Wei Ming - 980512-07-5531"
    assert names_ids(t) == [("AHMAD BIN ALI", "010203-04-5678"), ("NUR AISYAH BINTI AHMAD", "990101-01-1234"), ("LIM WEI MING", "980512-07-5531")]


def test_extra_info_email_phone_not_taken_as_id():
    recs = parse_text("Raj a/l Kumar, raj@example.com, 012-3456789, 880808088888")["records"]
    assert recs[0]["name"] == "RAJ A/L KUMAR"
    assert recs[0]["idNumber"] == "880808-08-8888"
    assert recs[0]["extra"]["Email"] == "raj@example.com"


def test_names_with_id_like_words_are_kept():
    assert names_ids("Idris bin Ahmad 010203045678") == [("IDRIS BIN AHMAD", "010203-04-5678")]
    assert names_ids("Missing Id Person")[0][0] == "MISSING ID PERSON"


def test_uppercase_and_punctuation_preserved():
    assert normalize_name("Nur Aisyah binti Ahmad") == "NUR AISYAH BINTI AHMAD"
    assert normalize_name("Mary O'Brien-Smith") == "MARY O'BRIEN-SMITH"
    assert normalize_name("Priya a/p Raman") == "PRIYA A/P RAMAN"
    assert normalize_name("john doe", uppercase=False) == "john doe"


def test_uppercase_option_off():
    assert names_ids("John Doe 123456789012", uppercase=False) == [("John Doe", "123456-78-9012")]


@pytest.mark.parametrize("raw,expected", [
    ("010203045678", "010203-04-5678"), ("990101011234", "990101-01-1234"), ("123456789012", "123456-78-9012"),
    ("010203-04-5678", "010203-04-5678"), ("010203 04 5678", "010203-04-5678"), ("0102030-45678", "010203-04-5678"),
])
def test_mykad_formatting_preserves_leading_zeros(raw, expected):
    v, t, flags = normalize_id(raw, "mykad")
    assert v == expected and t == "mykad" and isinstance(v, str)


def test_invalid_ids_kept_and_flagged():
    v, t, f = normalize_id("12345678", "mykad")
    assert v == "12345678" and "id_not_12_digits" in f
    v, t, f = normalize_id("10203045678", "mykad")       # Excel lost leading zero
    assert v == "10203045678" and "possible_lost_leading_zero" in f
    v, t, f = normalize_id("1234567890123", "mykad")      # 13 digits never truncated
    assert v == "1234567890123"
    v, t, f = normalize_id("A12345678", "mykad")
    assert v == "A12345678" and t == "passport"


def test_id_modes():
    assert normalize_id("010203-04-5678", "none")[0] == "010203045678"
    assert normalize_id(" 0102 03-04 ", "preserve")[0] == "0102 03-04"
    assert normalize_id("010203045678", "custom", "####-####-####")[0] == "0102-0304-5678"
    assert "id_pattern_mismatch" in normalize_id("0102", "custom", "####-####-####")[2]
    assert apply_custom_pattern("AB123", "##-###") == "AB-123"


def test_missing_fields_and_duplicates():
    recs = validate(parse_text("John Doe 123456789012\nJohn Doe 123456789012\nJane 123456789012\nNoId Person\n987654321098")["records"])
    flags = [set(r["flags"]) for r in recs]
    assert "duplicate_record" in flags[0] and "duplicate_record" in flags[1]
    assert "duplicate_id" in flags[2]
    assert recs[3]["idNumber"] == "987654-32-1098" or "missing_id" in flags[3]


def test_ambiguous_records_not_dropped():
    res = parse_text("Ahmad\nSiti\n123456789012\n???")
    names = [r["name"] for r in res["records"]]
    assert "AHMAD" in names and "SITI" in names
    assert res["unparsed"] == ["???"]
    ahmad = next(r for r in res["records"] if r["name"] == "AHMAD")
    assert "missing_id" in ahmad["flags"]


def test_format_mykad_helper():
    assert format_mykad("010203045678") == "010203-04-5678"
    assert format_mykad("01020304567") is None
