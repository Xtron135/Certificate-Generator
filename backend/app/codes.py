"""QR code (via segno) and Code 128 barcode generation as vector module data."""
from __future__ import annotations

from functools import lru_cache

# Code 128 bar/space width patterns, values 0..106 (106 = STOP, 7 elements incl. final bar)
_C128 = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
]


def code128_values(text: str) -> list[int]:
    text = text or " "
    if len(text) >= 4 and len(text) % 2 == 0 and text.isdigit():
        vals = [105] + [int(text[i:i + 2]) for i in range(0, len(text), 2)]
    else:
        vals = [104]
        for ch in text:
            o = ord(ch)
            if o < 32 or o > 126:
                o = ord("?")
            vals.append(o - 32)
    check = vals[0]
    for i, v in enumerate(vals[1:], start=1):
        check += i * v
    vals.append(check % 103)
    vals.append(106)
    return vals


@lru_cache(maxsize=512)
def code128_bars(text: str) -> dict:
    """Return {'bars': [[x, w], ...], 'total': modules} with x/w in module units (quiet zone 10 each side)."""
    x = 10
    bars = []
    for v in code128_values(text):
        pat = _C128[v]
        for i, ch in enumerate(pat):
            w = int(ch)
            if i % 2 == 0:
                bars.append([x, w])
            x += w
    return {"bars": bars, "total": x + 10}


@lru_cache(maxsize=512)
def qr_matrix(text: str, ecc: str = "M", border: int = 2) -> list[list[int]]:
    import segno
    q = segno.make(text or " ", error=(ecc or "M").lower(), micro=False)
    return [[1 if v else 0 for v in row] for row in q.matrix_iter(scale=1, border=border)]
