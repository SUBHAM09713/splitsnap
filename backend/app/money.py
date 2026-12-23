"""Reading prices printed on receipts.

Receipts write the same number many ways: 1,250.00 (India, US), 1.250,00
(much of Europe), 25,000 or 25.000 (rupiah, no decimals), "Rs. 120",
"120.-". Everything is kept in integer minor units (paise / cents) so the
splitting maths never meets a float.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# a number with optional thousands separators and decimals, e.g. 1,250.00
_NUM = re.compile(r"(?<![\w.,])[-]?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?(?![\w])|(?<![\w.,])[-]?\d+(?:[.,]\d{1,2})?(?![\w])")
_CURRENCY = re.compile(r"(rs\.?|inr|₹|\$|€|£|rp\.?|idr)", re.I)


def parse_number(token: str) -> Decimal | None:
    """Turn one printed amount into a Decimal, or None if it is not one."""
    s = _CURRENCY.sub("", token).strip()
    if s.endswith(".-") or s.endswith(",-"):
        s = s[:-2]          # "120.-" style
    s = s.replace(" ", "")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()-")
    if not s or not re.fullmatch(r"[\d.,]+", s) or not s[0].isdigit():
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        whole, _, frac = s.rpartition(dec)
        if len(frac) not in (1, 2):           # e.g. 1.250,000 → both are thousands
            whole, frac = s, ""
        s = whole.replace(thou, "").replace(dec, "") + ("." + frac if frac else "")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            s = parts[0] + "." + parts[1]       # decimal separator
        elif all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)                  # thousands separators
        else:
            return None
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if neg else value


def find_amounts(text: str) -> list[tuple[Decimal, int, int]]:
    """All amounts in a line as (value, start, end), left to right."""
    out = []
    for m in _NUM.finditer(text):
        v = parse_number(m.group())
        if v is not None:
            out.append((v, m.start(), m.end()))
    return out


def to_minor(value: Decimal, decimals: int = 2) -> int:
    return int((value * (10 ** decimals)).to_integral_value())


def fmt(minor: int, decimals: int = 2) -> str:
    if decimals == 0:
        return f"{minor:,}"
    sign = "-" if minor < 0 else ""
    minor = abs(minor)
    return f"{sign}{minor // 10**decimals:,}.{minor % 10**decimals:0{decimals}d}"
