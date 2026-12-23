"""From OCR boxes to a structured bill.

OCR gives words with positions. Receipts are tables without lines, so the
first job is putting words back into rows by their height on the page. Each
row is then read as an item, a summary line (subtotal, tax, service, total,
discount) or noise (address, phone, cashier, payment).

The parser never trusts itself blindly: it checks whether the items plus tax
and service add up to the printed total and reports that, so the app can tell
the user "totals check out" or "please review these lines".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from statistics import median

from .money import find_amounts, to_minor


@dataclass
class Box:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return max(self.y1 - self.y0, 1.0)


@dataclass
class Item:
    name: str
    qty: int
    price: int  # line total, minor units


@dataclass
class ParsedBill:
    items: list[Item] = field(default_factory=list)
    subtotal: int | None = None
    tax: int = 0
    service: int = 0
    discount: int = 0
    total: int | None = None
    decimals: int = 2
    rows: list[str] = field(default_factory=list)

    @property
    def items_sum(self) -> int:
        return sum(i.price for i in self.items)

    @property
    def expected_total(self) -> int:
        return self.items_sum + self.tax + self.service - self.discount

    @property
    def consistent(self) -> bool:
        """Do the parsed parts add up to the printed total (within 1 unit)?"""
        if self.total is None or not self.items:
            return False
        tol = 10 ** self.decimals  # rounding on the bill, e.g. "round off 0.40"
        return abs(self.expected_total - self.total) <= tol

    def to_dict(self) -> dict:
        d = asdict(self)
        d["items_sum"] = self.items_sum
        d["consistent"] = self.consistent
        return d


SUMMARY = [
    ("subtotal", re.compile(r"\bsub\s*-?\s*total\b|\bsubttl\b|\bsub\s*ttl\b|\bamount\s+before", re.I)),
    ("tax", re.compile(r"\b(c?s?gst|igst|vat|tax|pb\s*1|ppn|cess)\b", re.I)),
    ("service", re.compile(r"\b(service|svc|srv)\b", re.I)),
    ("discount", re.compile(r"\b(disc(ount)?|promo|off)\b", re.I)),
    ("total", re.compile(r"\b(grand\s*total|total|net\s*amount|amount\s*(due|payable)|ttl|bill\s*amount)\b", re.I)),
]
NOISE = re.compile(
    r"\b(cash|change|kembali|card|visa|master|upi|paid|tender|tunai|debit|credit|"
    r"round\s*off|rounding|phone|tel|gstin|fssai|invoice|table|cashier|waiter|"
    r"date|time|thank|welcome|order\s*no|bill\s*no|items?\s*:|qty\s*:|kasir)\b",
    re.I,
)
QTY = re.compile(r"^\s*(\d{1,2})\s*[xX×]\s+|^\s*[xX×]\s*(\d{1,2})\s+|^\s*(\d{1,2})\s+(?=[A-Za-z])")
QTY_SUFFIX = re.compile(r"\s+[xX×]\s*(\d{1,2})\s*$|\s+(\d{1,2})\s*[xX×@]\s*$")


def clean_name(name: str) -> str:
    """Undo common OCR damage in item names: "ButterNaan", "Sweet,Lassi"."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", name)      # split glued words
    name = re.sub(r"(?<=[A-Za-z])[.,;:_](?=[A-Za-z])", " ", name)  # stray punctuation
    return " ".join(name.split()).strip(" .:-*@,")


def group_rows(boxes: list[Box]) -> list[list[Box]]:
    """Group boxes into text rows by vertical position."""
    if not boxes:
        return []
    tol = 0.55 * median(b.h for b in boxes)
    rows: list[list[Box]] = []
    for b in sorted(boxes, key=lambda b: b.yc):
        if rows and abs(b.yc - sum(x.yc for x in rows[-1]) / len(rows[-1])) <= tol:
            rows[-1].append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b.x0) for r in rows]


def _letters(s: str) -> int:
    return sum(c.isalpha() for c in s)


def _guess_decimals(lines: list[str]) -> int:
    """2 if prices are written with cents (12.50), 0 if not (25,000)."""
    with_cents = sum(bool(re.search(r"\d[.,]\d{2}(?!\d)", l)) for l in lines)
    thousands = sum(bool(re.search(r"\d[.,]\d{3}(?!\d)", l)) for l in lines)
    return 0 if thousands > with_cents else 2


def parse_lines(lines: list[str]) -> ParsedBill:
    """Parse receipt rows (already in reading order) into a bill."""
    bill = ParsedBill(rows=list(lines))
    bill.decimals = dec = _guess_decimals(lines)
    pending_name: str | None = None
    seen_total = False

    for raw in lines:
        line = " ".join(raw.split())
        # OCR often reads a decimal point as a colon: "640:00" -> "640.00"
        line = re.sub(r"(\d):(\d{2})(?![\d:])", r"\1.\2", line)
        line = re.sub(r"(\d):(\d)%", r"\1.\2%", line)
        amounts = find_amounts(line)
        # drop numbers that are clearly not money: percentages, times, long ids
        amounts = [a for a in amounts if not line[a[2]:a[2] + 1] == "%"]
        kind = next((k for k, rx in SUMMARY if rx.search(line)), None)

        if not amounts:
            # a name whose price sits on the next row (common on narrow receipts)
            if kind is None and not NOISE.search(line) and _letters(line) >= 3 and not seen_total:
                pending_name = line
            continue

        value = to_minor(abs(amounts[-1][0]), dec)

        if kind is not None:
            pending_name = None
            if kind == "total":
                if bill.total is None:      # the first total; later ones are usually payment
                    bill.total = value
                seen_total = True
            elif kind == "subtotal":
                bill.subtotal = value
            elif kind == "tax":
                bill.tax += value
            elif kind == "service":
                bill.service += value
            elif kind == "discount":
                bill.discount += value
            continue

        if seen_total or NOISE.search(line):
            pending_name = None
            continue

        # numbers after the last letter are the price columns; earlier ones belong to the name
        last_alpha = max((k for k, c in enumerate(line) if c.isalpha()), default=-1)
        tail = [a for a in amounts if a[1] > last_alpha] or amounts[-1:]
        name = line[: tail[0][1]].strip(" .:-*@")
        if _letters(name) < 2:
            # only a row of bare numbers can borrow the name from the row above
            if pending_name is None or _letters(line) >= 2:
                pending_name = None
                continue
            name, pending_name = pending_name, None
            # a row of just numbers under a name: "2 30,000 60,000"
            nums = amounts
            qty = int(amounts[0][0]) if len(nums) >= 2 and amounts[0][0] == int(amounts[0][0]) and 0 < amounts[0][0] < 50 else 1
            bill.items.append(Item(name=clean_name(name), qty=qty, price=value))
            continue
        pending_name = None

        qty = 1
        m = QTY.match(name)
        if m:
            qty = int(next(g for g in m.groups() if g))
            name = name[m.end():]
        else:
            m = QTY_SUFFIX.search(name)
            if m:
                qty = int(m.group(1) or m.group(2))
                name = name[: m.start()]
        # "Paneer Tikka 2 180.00 360.00": a qty printed between name and prices
        if qty == 1 and len(tail) == 3:
            first = tail[0][0]
            if first == int(first) and 0 < first < 50:
                qty = int(first)
        name = name.strip(" .:-*@")
        if _letters(name) >= 2:
            bill.items.append(Item(name=clean_name(name), qty=max(qty, 1), price=value))
    return bill


def parse_boxes(boxes: list[Box]) -> ParsedBill:
    rows = group_rows(boxes)
    return parse_lines([" ".join(b.text for b in r) for r in rows])
