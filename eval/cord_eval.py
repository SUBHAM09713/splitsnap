"""How well does SplitSnap read real receipts?

CORD v2 (Clova AI) has 100 labelled test receipts photographed in Indonesian
shops and restaurants: every menu line, its price and the total. Each
receipt is parsed two ways:

  perfect OCR  - the dataset's own word boxes and text, so only the parser
                 can make mistakes
  RapidOCR     - the same models the app uses on a real photo

The gap between the two is the cost of reading the photo; the gap between
perfect OCR and 100% is the cost of understanding the layout.

  python eval/cord_eval.py validation  # the split the parser rules were tuned on
  python eval/cord_eval.py test        # reported numbers; writes results/cord_test.json
"""
from __future__ import annotations

import io
import json
import sys
import time
from collections import Counter
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.money import find_amounts  # noqa: E402
from app.parser import Box, parse_boxes  # noqa: E402

REPO = "naver-clova-ix/cord-v2"
SPLIT = sys.argv[1] if len(sys.argv) > 1 else "test"   # tune on validation, report on test
CACHE = ROOT / "data" / f"cord_{SPLIT}.parquet"


def load():
    import pandas as pd
    import requests
    if not CACHE.exists():
        CACHE.parent.mkdir(exist_ok=True)
        urls = requests.get(f"https://huggingface.co/api/datasets/{REPO}/parquet/default/{SPLIT}", timeout=60).json()
        frames = [pd.read_parquet(io.BytesIO(requests.get(u, timeout=600).content)) for u in urls]
        pd.concat(frames).to_parquet(CACHE)
    return pd.read_parquet(CACHE)


def money(s) -> Decimal | None:
    a = find_amounts(str(s)) if s is not None else []
    return abs(a[-1][0]) if a else None


def truth(gt: dict):
    p = gt["gt_parse"]
    menu = p.get("menu", [])
    menu = [menu] if isinstance(menu, dict) else menu
    items = []
    for m in menu:
        price = money(m.get("price"))
        nm = m.get("nm")
        nm = " ".join(nm) if isinstance(nm, list) else nm
        if price is not None and nm:
            items.append((str(nm), price))
    tot = p.get("total", {})
    tot = tot[0] if isinstance(tot, list) else tot
    total = money(tot.get("total_price")) if isinstance(tot, dict) else None
    return items, total


def perfect_boxes(gt: dict) -> list[Box]:
    out = []
    for line in gt["valid_line"]:
        for w in line["words"]:
            q = w["quad"]
            xs, ys = [q["x1"], q["x2"], q["x3"], q["x4"]], [q["y1"], q["y2"], q["y3"], q["y4"]]
            if w["text"].strip():
                out.append(Box(w["text"], min(xs), min(ys), max(xs), max(ys)))
    return out


def score(parsed, items_true, total_true):
    scale = Decimal(10) ** parsed.decimals
    pred = [(i.name, Decimal(i.price) / scale) for i in parsed.items]
    pt, tt = Counter(p for _, p in pred), Counter(p for _, p in items_true)
    hit = sum((pt & tt).values())
    named = 0
    used = set()
    for n, p in items_true:
        for k, (pn, pp) in enumerate(pred):
            if k not in used and pp == p and SequenceMatcher(None, n.lower(), pn.lower()).ratio() >= 0.7:
                named += 1
                used.add(k)
                break
    total_pred = Decimal(parsed.total) / scale if parsed.total is not None else None
    total_ok = total_true is not None and total_pred == total_true
    return {
        "n_true": len(items_true), "n_pred": len(pred), "price_hits": hit, "name_hits": named,
        "total_ok": total_ok, "consistent": parsed.consistent,
        "all_ok": total_ok and pt == tt,
    }


def summarise(rows):
    tp = sum(r["price_hits"] for r in rows)
    npred = sum(r["n_pred"] for r in rows)
    ntrue = sum(r["n_true"] for r in rows)
    p, r_ = tp / max(npred, 1), tp / max(ntrue, 1)
    flagged = [r for r in rows if r["consistent"]]
    return {
        "receipts": len(rows),
        "total_accuracy": sum(r["total_ok"] for r in rows) / len(rows),
        "item_price_precision": p, "item_price_recall": r_,
        "item_price_f1": 2 * p * r_ / max(p + r_, 1e-9),
        "item_name_and_price_recall": sum(r["name_hits"] for r in rows) / max(ntrue, 1),
        "whole_bill_exact": sum(r["all_ok"] for r in rows) / len(rows),
        "flagged_consistent": len(flagged) / len(rows),
        "exact_when_flagged_consistent": (sum(r["all_ok"] for r in flagged) / len(flagged)) if flagged else None,
        "exact_when_not_flagged": (sum(r["all_ok"] for r in rows if not r["consistent"]) /
                                   max(1, len(rows) - len(flagged))),
    }


def main():
    sys.path.insert(0, str(ROOT / "backend"))
    from app.ocr import read_boxes, load_image

    df = load()
    per = []
    secs = []
    for k, row in df.reset_index(drop=True).iterrows():
        gt = json.loads(row["ground_truth"])
        items, total = truth(gt)
        a = score(parse_boxes(perfect_boxes(gt)), items, total)
        img = load_image(row["image"]["bytes"])
        t0 = time.perf_counter()
        parsed = parse_boxes(read_boxes(img))
        secs.append(time.perf_counter() - t0)
        b = score(parsed, items, total)
        per.append({"idx": k, **{f"perfect_{x}": v for x, v in a.items()}, **{f"ocr_{x}": v for x, v in b.items()},
                    "ocr_text": " | ".join(parsed.rows)[:600]})
        if k % 10 == 0:
            print(k, a["all_ok"], b["all_ok"], f"{secs[-1]:.2f}s", flush=True)

    def sub(prefix):
        return [{x[len(prefix):]: v for x, v in r.items() if x.startswith(prefix)} for r in per]

    out = {"perfect_ocr": summarise(sub("perfect_")), "rapidocr": summarise(sub("ocr_")),
           "seconds_per_receipt_median": sorted(secs)[len(secs) // 2]}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / f"cord_{SPLIT}.json").write_text(json.dumps(out, indent=2))
    import pandas as pd
    pd.DataFrame(per).to_csv(ROOT / "results" / f"cord_{SPLIT}_per_receipt.csv", index=False)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
