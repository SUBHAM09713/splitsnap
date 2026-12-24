# 🧾 SplitSnap: split a restaurant bill from a photo

[![tests](https://github.com/SUBHAM09713/splitsnap/actions/workflows/tests.yml/badge.svg)](https://github.com/SUBHAM09713/splitsnap/actions/workflows/tests.yml)

**Live demo: [splitsnap-xkai.onrender.com](https://splitsnap-xkai.onrender.com)**. It runs on Render's free plan, so the first visit can take about a minute to wake up and reading a bill takes about 90 seconds on a tenth of a CPU. On a laptop it's about 2 seconds.

A full-stack AI app. Photograph a bill, and OCR reads every dish, the tax and the total. You share a link, everyone taps what they ate on their own phone, and the app works out who owes whom, to the paisa.

**FastAPI · React + TypeScript (Vite) · SQLite · RapidOCR (PaddleOCR models in ONNX) · Docker · GitHub Actions**

<p>
<img src="assets/bill_desktop.png" width="62%" alt="Bill page on desktop">
<img src="assets/bill_phone.png" width="28%" alt="Bill page on a phone">
</p>

*Two people on two devices. Subham (laptop) and Ananya (phone) each tapped their dishes; shared dishes split between them; a 10% tip was spread in proportion to what each ate. Shares add up exactly: ₹883.30 + ₹1,512.50 = ₹2,395.80.*

## Why it's more than an OCR demo

| Problem | What SplitSnap does |
|---|---|
| OCR gives scattered words, not a table | Groups words into rows by their height on the page, then reads each row as an item, a summary line (subtotal, tax, service, discount, total) or noise (address, GSTIN, cash, change) |
| You can't see whether the reading is right | **Self-check:** items + tax + service − discount must equal the printed total. A green banner means it adds up; amber means "check these lines", with the photo one tap away |
| Prices are printed every way: `1,250.00`, `1.250,00`, `25,000`, `Rs. 120`, `120.-` | One money parser handles them all, and every amount is stored as integer paise, never as a float |
| OCR misreads `640.00` as `640:00` and `Butter Naan` as `ButterNaan` | Targeted repairs for these errors, found by testing real OCR output |
| Splitting tax evenly is unfair to the person who had a salad | Tax, service charge, tip and discounts are spread **in proportion to what each person ate** |
| Rounding loses or invents paise | Largest-remainder rounding, so shares always add up **exactly** to the bill (property-tested on 800 random bills) |
| Settling up is a mess | Greedy debt matching gives at most n−1 payments, and works when several people paid |

## How well it reads real receipts

Tested on **CORD v2** (Clova AI): 100 held-out test receipts photographed in Indonesian shops and restaurants, with every item, price and total labelled by hand. Each receipt is parsed twice: once from the dataset's own typed text ("perfect OCR", so only the parser can be wrong), and once from a real OCR reading of the photo.

| CORD test set, 100 receipts | parser v1 | **parser v2** | v2 with perfect OCR |
|---|---|---|---|
| total read correctly | 58% | 59% | 77% |
| item prices found (F1) | 0.78 | 0.79 | 0.88 |
| **whole bill exactly right** | 27% | **35%** | 53% |
| **when it says "adds up", the bill is exactly right** | 60% | **79%** | 84% |
| when it says "check this", the bill is exactly right | 5% | 3% | 10% |

* **The self-check is the useful part.** When the app shows the green "adds up" banner, the whole bill is exactly right 79% of the time. When it doesn't, it's right only 3% of the time, so the banner reliably tells you whether to look at the photo.
* **OCR costs about 18 points** of whole-bill accuracy (53% → 35%), the gap between perfect text and the real photo.
* **v2 came from studying failures on CORD's separate validation set, never the test set.** Fixes: grand totals beating earlier subtotals, labels and amounts split across two rows, item-count lines mistaken for totals, wrapped item names, Indonesian tax and service words, leading product codes, and negative lines as discounts. On validation, whole-bill accuracy went 59% → 77% (perfect OCR). On the untouched test set it went 41% → 53%: a smaller gain, which is the expected cost of tuning on one set and testing on another.
* Median OCR + parsing time on a laptop CPU: **1.7–2.5 s per receipt**.

Results: [`results/cord_test.json`](results/cord_test.json), [`results/cord_validation.json`](results/cord_validation.json), and v1 in [`results/cord_test_v1.json`](results/cord_test_v1.json).

## Architecture

```
React (Vite, TS) ──fetch──▶ FastAPI ──▶ SQLite (bills, items, people, claims)
   │  polls every 3 s for        │
   │  friends' taps              ├─▶ ocr.py     RapidOCR: detect + recognise text (CPU, about 1.5 s per bill)
   │                             ├─▶ parser.py  rows → items / tax / total + self-check
   └─ optimistic UI on tap       └─▶ split.py   fair shares + settle-up (pure functions, no I/O)
```

* **API:** `POST /api/bills/scan` (photo), `POST /api/bills` (typed items), `GET /api/bills/{id}` (bill, split and transfers), `PUT …/items` (fix a misread line; keeps everyone's taps), `POST …/people`, `PUT …/claims`, `PATCH …` (tip, payer, total).
* **Share link = bill id.** It's a random 8-character URL token. Anyone with the link can join and tap, which is the point. There are no accounts.
* **Uploads:** 8 MB cap. Phone photos are rotated using their EXIF data and resized before OCR.

## Run it

```bash
docker build -t splitsnap . && docker run -p 7860:7860 splitsnap
# open http://localhost:7860 and press "Try a sample bill"
```

Or for development:

```bash
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload          # API on :8000
cd frontend && npm install && npm run dev               # UI on :5173, /api proxied
```

## Tests

```bash
pytest -q                     # 35 tests: money parsing, receipt parsing, split maths, full API flow
cd frontend && npm test       # money formatting / input parsing
python eval/cord_eval.py validation   # tune on this split
python eval/cord_eval.py test         # report on this one
```

CI runs both suites and a production frontend build on every push.

## Known limitations

* **One-digit quantities are often missed.** The text detector skips a lone digit in the quantity column. That's cosmetic: splitting uses each line's total, which is read correctly, and quantities can be fixed by hand.
* The parser is rule-based. It's fast, transparent and easy to debug, but unusual layouts (two-column bills, items wrapped onto three lines) need the edit screen. A small layout model, such as Donut fine-tuned on CORD, is the natural next step.
* Live sync is polling, not WebSockets. That's fine for a table of friends but not for thousands of users.
* SQLite in `/tmp` in the container, so bills disappear on restart. Point `SPLITSNAP_DB` at a volume to keep them.
* The demo receipt is generated by `scripts/make_sample.py` and is not a photo of a real bill, so the repo holds no one's personal data.
