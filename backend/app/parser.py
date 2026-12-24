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
    ("subtotal", re.compile(r"\bsub\s*-?\s*total\b|\bsubttl\b|\bsub\s*ttl\b|\bamount\s+before|\bnet\s*total\b|"
                            r"\bnet\d?\s*amt\b|\bnet\s*sales\b|\btotal\s*sales\b|\btaxable\b", re.I)),
    ("tax", re.compile(r"(?<![a-z])(c?s?gst|igst|vat|tax|pb\s*1|ppn|cess|pajak|p\.?\s*rest(o)?)(?![a-z])", re.I)),  # "SGST2.5%" too
    ("service", re.compile(r"\b(service|servi\w*|svc|srv|s\s*/\s*c|suc\s*chg|svc\s*chg|srv\s*chg)\b", re.I)),
    ("discount", re.compile(r"\b(disc(ount)?|promo|off|potongan|diskon)\b", re.I)),
    ("total", re.compile(r"(?<![a-z])(grand\s*total|gran\s*d\s*total|total|net\s*amount|amount\s*(due|payable)|ttl|"
                         r"bill\s*amount|tagihan)\b", re.I)),
]
GRAND = re.compile(r"grand\s*total|gran\s*d\s*total|amount\s*(due|payable)|total\s*bayar|net\s*payable", re.I)
# "Total Item: 2", "Jumlah Item 1", "6 Items": a count, not money
ITEM_COUNT = re.compile(r"\b(total\s*)?(items?|qty|quantity)\b\s*[:=]?\s*\d+\s*$|\bjumlah\s*item|\d\s*x?\s*items?\b", re.I)
# money changing hands after the meal: never an item, never the bill total
PAYMENT = re.compile(r"\b(cash|chang\w*|kembali\w*|card|visa|master\w*|upi|paid|tender\w*|tunai|debit|credit|"
                     r"uang|pembayaran|gopay|ovo|edc|bca|bni|bri|mandiri|e-?gift)\b|^\s*bayar\b", re.I)
NOISE = re.compile(
    r"\b(round\s*off|rounding|phone|tel|telp|gstin|fssai|invoice|table|meja|cashier|waiter|kasir|"
    r"date|time|tanggal|jam|thank|terima|welcome|order\s*no|bill\s*no|no\s*bill|npwp)\b",
    re.I,
)
CURRENCY_WORD = re.compile(r"\s*\b(rp|rs|inr|idr)\.?\s*$", re.I)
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
    if with_cents == 0:
        return 0          # whole units only ("30000", "Tea 20")
    return 0 if thousands > with_cents else 2


def parse_lines(lines: list[str]) -> ParsedBill:
    """Parse receipt rows (already in reading order) into a bill."""
    bill = ParsedBill(rows=list(lines))
    bill.decimals = dec = _guess_decimals(lines)
    pending_name: str | None = None   # a name whose price is on the next row
    pending_kind: str | None = None   # a "Total" label whose amount is on the next row
    last_was_item = False
    pending_from_item = False         # the pending name came right after an item row
    seen_total = False

    def flush_continuation():
        """A name-only row after an item that no price row claimed: it was the item's second line."""
        nonlocal pending_name
        if pending_name is not None and pending_from_item and bill.items:
            bill.items[-1].name = clean_name(bill.items[-1].name + " " + pending_name)
        pending_name = None

    totals: list[tuple[int, bool]] = []   # (value, is it a "grand total")

    def add_summary(kind: str, value: int, grand: bool = False):
        nonlocal seen_total
        if kind == "total":
            totals.append((value, grand))
            seen_total = True
        elif kind == "subtotal":
            bill.subtotal = value
        elif kind == "tax":
            bill.tax += value
        elif kind == "service":
            bill.service += value
        elif kind == "discount":
            bill.discount += value

    for raw in lines:
        line = " ".join(raw.split())
        # OCR often reads a decimal point as a colon: "640:00" -> "640.00"
        line = re.sub(r"(\d):(\d{2})(?![\d:])", r"\1.\2", line)
        line = re.sub(r"(\d):(\d)%", r"\1.\2%", line)
        line = re.sub(r"^\d{3,}\s*-\s*(?=[A-Za-z])", "", line)   # product codes: "4003-Blueberry Fuji"
        amounts = find_amounts(line)
        # drop numbers that are clearly not money: percentages
        amounts = [a for a in amounts if not line[a[2]:a[2] + 1] == "%"]
        if ITEM_COUNT.search(line):
            pending_name = pending_kind = None
            last_was_item = False
            continue
        kind = next((k for k, rx in SUMMARY if rx.search(line)), None)
        # "Discount BCA 15%" names a bank but is still a discount
        payment = bool(PAYMENT.search(line)) and kind != "discount"
        if payment:
            kind = None
        letters = _letters(CURRENCY_WORD.sub("", re.sub(r"\b(rp|rs)\b\.?", "", line, flags=re.I)))

        if not amounts:
            if kind is not None:
                flush_continuation()
                pending_kind = "grand" if kind == "total" and GRAND.search(line) else kind
            elif payment or NOISE.search(line) or seen_total or letters < 3:
                pending_name = pending_kind = None
            elif pending_name is not None and pending_from_item:
                # two name rows after an item: the first was the item's second line
                flush_continuation()
                pending_name, pending_from_item = line, False
            else:
                pending_from_item = last_was_item
                pending_name = line
            last_was_item = False
            continue

        value = to_minor(abs(amounts[-1][0]), dec)

        if letters < 2 and pending_kind is not None:
            add_summary("total" if pending_kind == "grand" else pending_kind, value,
                        pending_kind == "grand")          # "Total" / "20,000" on two rows
            pending_kind = pending_name = None
            last_was_item = False
            continue
        pending_kind = None

        if kind is not None:
            flush_continuation()
            add_summary(kind, value, bool(GRAND.search(line)))
            last_was_item = False
            continue

        if seen_total or payment or NOISE.search(line):
            pending_name = None
            last_was_item = False
            continue

        negative = amounts[-1][0] < 0 or bool(re.search(r"-\s*(rp\.?|rs\.?|₹)?\s*[\d.,]+\s*$", line, re.I))

        # numbers after the last letter are the price columns; earlier ones belong to the name
        last_alpha = max((k for k, c in enumerate(line) if c.isalpha()), default=-1)
        tail = [a for a in amounts if a[1] > last_alpha] or amounts[-1:]
        name = CURRENCY_WORD.sub("", line[: tail[0][1]]).strip(" .:-*@")
        if _letters(name) < 2:
            # only a row of bare numbers can borrow the name from the row above
            if pending_name is None or letters >= 2:
                flush_continuation()
                last_was_item = False
                continue
            name, pending_name = pending_name, None
            qty = int(amounts[0][0]) if len(amounts) >= 2 and amounts[0][0] == int(amounts[0][0]) and 0 < amounts[0][0] < 50 else 1
            bill.items.append(Item(name=clean_name(name), qty=qty, price=value))
            last_was_item = True
            continue
        flush_continuation()

        if negative:                                   # "Disc item  -7,800"
            bill.discount += value
            last_was_item = False
            continue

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
            last_was_item = True
        else:
            last_was_item = False
    # "Total 51,636 / Tax 5,164 / Grand Total 56,800": the grand total wins;
    # otherwise the last total before payment lines (payment lines never count)
    grand = [v for v, g in totals if g]
    bill.total = grand[-1] if grand else (totals[-1][0] if totals else None)
    return bill


def parse_boxes(boxes: list[Box]) -> ParsedBill:
    rows = group_rows(boxes)
    return parse_lines([" ".join(b.text for b in r) for r in rows])
