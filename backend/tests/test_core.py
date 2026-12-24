import random
from decimal import Decimal

import pytest

from app.money import parse_number, to_minor, fmt
from app.parser import Box, parse_lines, parse_boxes, clean_name, group_rows
from app.split import compute_shares, settle, _largest_remainder


@pytest.mark.parametrize("s,v", [
    ("1,250.00", "1250.00"), ("1.250,00", "1250.00"), ("25,000", "25000"), ("25.000", "25000"),
    ("Rs. 120", "120"), ("₹99.50", "99.50"), ("120.-", "120"), ("3.5", "3.5"), ("1,234,567", "1234567"),
])
def test_parse_number(s, v):
    assert parse_number(s) == Decimal(v)


@pytest.mark.parametrize("s", ["abc", "12,34,5", "", "-", "1.2.3.4"])
def test_parse_number_rejects(s):
    assert parse_number(s) is None


def test_minor_and_format():
    assert to_minor(Decimal("12.5")) == 1250
    assert fmt(123456) == "1,234.56" and fmt(25000, 0) == "25,000" and fmt(-5) == "-0.05"


def test_indian_bill():
    b = parse_lines([
        "SPICE ROUTE KITCHEN", "12 MG Road, Bengaluru", "GSTIN 29ABCDE1234F1Z5",
        "Paneer Tikka 280.00", "2 x Butter Naan 120.00", "Chicken Biryani 2 320.00 640.00",
        "Sub Total 1,040.00", "CGST 2.5% 26.00", "SGST 2.5% 26.00", "Service Charge 5% 52.00",
        "Grand Total 1,144.00", "Cash 1,200.00", "Change 56.00",
    ])
    assert [(i.name, i.qty, i.price) for i in b.items] == [
        ("Paneer Tikka", 1, 28000), ("Butter Naan", 2, 12000), ("Chicken Biryani", 2, 64000)]
    assert (b.subtotal, b.tax, b.service, b.total) == (104000, 5200, 5200, 114400)
    assert b.consistent


def test_rupiah_bill_and_split_rows():
    # CORD-style: no decimals, names and prices sometimes on separate rows
    b = parse_lines(["Nasi Goreng", "1 25,000 25,000", "Es Teh 2 x 5,000 10,000",
                     "TOTAL 35,000", "CASH 50,000", "KEMBALI 15,000"])
    assert b.decimals == 0
    assert [(i.name, i.price) for i in b.items] == [("Nasi Goreng", 25000), ("Es Teh", 10000)]
    assert b.total == 35000 and b.consistent


def test_ocr_colon_and_discount():
    b = parse_lines(["Pizza 640:00", "Discount 10% 64:00", "Total 576.00"])
    assert b.items[0].price == 64000 and b.discount == 6400 and b.consistent


def test_inconsistent_flagged():
    b = parse_lines(["Tea 20.00", "Total 90.00"])
    assert not b.consistent


def test_clean_name():
    assert clean_name("ButterNaan") == "Butter Naan"
    assert clean_name("Sweet,Lassi") == "Sweet Lassi"


def test_group_rows_by_height():
    boxes = [Box("280.00", 500, 101, 560, 121), Box("Paneer Tikka", 30, 100, 200, 120),
             Box("Dal", 30, 140, 80, 160), Box("240.00", 500, 139, 560, 159)]
    rows = group_rows(boxes)
    assert [[b.text for b in r] for r in rows] == [["Paneer Tikka", "280.00"], ["Dal", "240.00"]]
    assert parse_boxes(boxes).items[1].price == 24000


def test_largest_remainder_exact():
    rng = random.Random(0)
    for _ in range(500):
        total = rng.randint(-5000, 100000)
        w = {str(i): rng.randint(0, 50) for i in range(rng.randint(1, 8))}
        assert sum(_largest_remainder(total, w).values()) == total


def test_shares_sum_to_total_always():
    rng = random.Random(1)
    for _ in range(300):
        people = [f"p{i}" for i in range(rng.randint(1, 6))]
        items = [{"id": str(k), "price": rng.randint(100, 50000),
                  "claimed_by": rng.sample(people, rng.randint(0, len(people)))} for k in range(rng.randint(1, 10))]
        total = sum(i["price"] for i in items) + rng.randint(-500, 8000)
        tip = rng.randint(0, 3000)
        s = compute_shares(items, people, total=total, tip=tip)
        assert sum(v["total"] for v in s["people"].values()) == total + tip


def test_tax_follows_food():
    items = [{"id": "a", "price": 30000, "claimed_by": ["A"]}, {"id": "b", "price": 10000, "claimed_by": ["B"]}]
    s = compute_shares(items, ["A", "B"], total=44000)  # 10% tax
    assert s["people"]["A"]["total"] == 33000 and s["people"]["B"]["total"] == 11000


def test_shared_and_unclaimed():
    items = [{"id": "a", "price": 1000, "claimed_by": ["A", "B", "C"]}, {"id": "b", "price": 300, "claimed_by": []}]
    s = compute_shares(items, ["A", "B", "C"])
    assert s["unclaimed"] == ["b"]
    assert sorted(v["total"] for v in s["people"].values()) == [433, 433, 434]


def test_settle_one_payer_and_many():
    assert sorted(settle({"A": 500, "B": 300, "C": 200}, {"A": 1000})) == [("B", "A", 300), ("C", "A", 200)]
    t = settle({"A": 400, "B": 400, "C": 400, "D": 400}, {"A": 1000, "B": 600})
    bal = {p: 0 for p in "ABCD"}
    for a, b, n in t:
        bal[a] += n; bal[b] -= n
    assert bal == {"A": -600, "B": -200, "C": 400, "D": 400} and len(t) <= 3
    with pytest.raises(ValueError):
        settle({"A": 10}, {"A": 5})


def test_grand_total_beats_first_total():
    b = parse_lines(["ISI CAMPUR 1 43,636 43,636", "A.MINERAL BOTOL 1 8,000 8,000", "TOTAL 51,636",
                     "TAX 10.00 % 5,164", "GRAND TOTAL 56,800", "TUNAI 110,000", "KEMBALI 53,200"])
    assert b.total == 56800 and b.tax == 5164 and b.consistent


def test_item_count_is_not_a_total():
    b = parse_lines(["Thai Iced Tea (L)", "1 16,363 16,363", "Jumlah Item 1", "Sub Total 16,363",
                     "Pajak Resto 1,636", "Grand Total 17,999"])
    assert [(i.name, i.price) for i in b.items] == [("Thai Iced Tea (L)", 16363)]
    assert b.total == 17999 and b.tax == 1636 and b.consistent


def test_label_and_amount_on_two_rows():
    b = parse_lines(["Lemon Tea (L) 25.000", "Subtotal", "25.000", "TOTAL", "25.000", "CASH 30.000", "CHANGED 5.000"])
    assert b.subtotal == 25000 and b.total == 25000 and len(b.items) == 1


def test_wrapped_name_and_product_code():
    b = parse_lines(["CHULPAN CHEESE 1 230,000", "DAK GALBI", "EL KEUN 1 120,000", "Sub Total 350,000",
                     "4003-Blueberry Fuji", "40.000 x1 40.000"])
    assert b.items[0].name == "CHULPAN CHEESE DAK GALBI"
    b = parse_lines(["4003-Blueberry Fuji", "40.000 x1 40.000", "Total Item: 1", "Total. 40.000"])
    assert [(i.name, i.price) for i in b.items] == [("Blueberry Fuji", 40000)] and b.total == 40000


def test_negative_line_is_a_discount_and_currency_words_dropped():
    b = parse_lines(["1 Mango Lemon Tea Rp 29,090", "1 Discount BCA 15% -Rp 4,364", "P.Rest 10 % 2,473",
                     "TOTAL: Rp 27,199", "Visa Rp 27,199"])
    assert [(i.name, i.price) for i in b.items] == [("Mango Lemon Tea", 29090)]
    assert b.discount == 4364 and b.tax == 2473 and b.total == 27199 and b.consistent


def test_tax_glued_to_rate():
    b = parse_lines(["Dosa 150.00", "CGST2.5% 3.75", "SGST2.5% 3.75", "Total 157.50"])
    assert [i.name for i in b.items] == ["Dosa"] and b.tax == 750 and b.consistent
