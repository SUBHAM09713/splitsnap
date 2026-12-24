"""SplitSnap API: photo of a bill in, fair split out."""
from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .parser import parse_boxes
from .split import compute_shares, settle

STATIC = Path(os.environ.get("SPLITSNAP_STATIC", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
SAMPLE = Path(__file__).resolve().parent / "sample_receipt.png"
MAX_UPLOAD = 8 * 1024 * 1024

app = FastAPI(title="SplitSnap", version="1.0")
db.init()


@app.on_event("startup")
def _warm():
    import threading
    from .ocr import warm_up
    threading.Thread(target=warm_up, daemon=True).start()


class ItemIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    qty: int = Field(default=1, ge=1, le=99)
    price: int = Field(ge=-10**9, le=10**9)


class BillIn(BaseModel):
    title: str = Field(default="Dinner", max_length=60)
    items: list[ItemIn] = Field(min_length=1, max_length=200)
    total: int | None = None
    decimals: int = Field(default=2, ge=0, le=2)


class BillPatch(BaseModel):
    title: str | None = Field(default=None, max_length=60)
    total: int | None = None
    tip: int | None = Field(default=None, ge=0)
    payer: str | None = None


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)


class ClaimsIn(BaseModel):
    person_id: str
    item_ids: list[str]


def _bill_or_404(bid: str) -> dict:
    bill = db.get_bill(bid)
    if bill is None:
        raise HTTPException(404, "bill not found")
    return bill


def _with_split(bill: dict) -> dict:
    pids = [p["id"] for p in bill["people"]]
    shares = compute_shares(bill["items"], pids, total=bill["total"], tip=bill["tip"] or 0)
    bill["split"] = shares
    if bill["payer"] in pids:
        owed = {p: v["total"] for p, v in shares["people"].items()}
        bill["transfers"] = [{"from": a, "to": b, "amount": n}
                             for a, b, n in settle(owed, {bill["payer"]: shares["total"]})]
    else:
        bill["transfers"] = []
    return bill


def _from_image(data: bytes, title: str) -> str:
    from .ocr import load_image, read_boxes  # heavy import, only when needed
    img = load_image(data)
    t0 = time.perf_counter()
    parsed = parse_boxes(read_boxes(img))
    info = parsed.to_dict()
    info["seconds"] = round(time.perf_counter() - t0, 2)
    items = [{"name": i.name, "qty": i.qty, "price": i.price} for i in parsed.items]
    if not items:
        raise HTTPException(422, "Couldn't find any priced items on that photo. Try a flatter, brighter shot, or add items by hand.")
    return db.create_bill(title, items, parsed.total, parsed.decimals, info, data)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/bills/scan")
async def scan(file: UploadFile = File(...), title: str = "Dinner"):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "image too large (8 MB max)")
    try:
        bid = _from_image(data, title)
    except HTTPException:
        raise
    except Exception as e:  # unreadable image etc.
        raise HTTPException(400, f"could not read that image: {type(e).__name__}")
    return {"id": bid}


@app.post("/api/bills/demo")
def demo():
    """Runs the real OCR pipeline on a sample restaurant bill."""
    return {"id": _from_image(SAMPLE.read_bytes(), "Sample dinner")}


@app.post("/api/bills")
def create(bill: BillIn):
    bid = db.create_bill(bill.title, [i.model_dump() for i in bill.items], bill.total, bill.decimals)
    return {"id": bid}


@app.get("/api/bills/{bid}")
def read(bid: str):
    return _with_split(_bill_or_404(bid))


@app.get("/api/bills/{bid}/image")
def image(bid: str):
    data = db.get_image(bid)
    if not data:
        raise HTTPException(404, "no image")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.patch("/api/bills/{bid}")
def patch(bid: str, p: BillPatch):
    bill = _bill_or_404(bid)
    fields = p.model_dump(exclude_unset=True)
    if "payer" in fields and fields["payer"] not in {x["id"] for x in bill["people"]}:
        raise HTTPException(400, "payer must be someone on the bill")
    db.update_bill(bid, **fields)
    return read(bid)


@app.put("/api/bills/{bid}/items")
def put_items(bid: str, items: list[ItemIn]):
    _bill_or_404(bid)
    db.replace_items(bid, [i.model_dump() for i in items])
    return read(bid)


@app.post("/api/bills/{bid}/people")
def join(bid: str, person: PersonIn):
    bill = _bill_or_404(bid)
    if len(bill["people"]) >= 30:
        raise HTTPException(400, "too many people on one bill")
    pid = db.add_person(bid, person.name.strip())
    return {"person_id": pid, "bill": read(bid)}


@app.put("/api/bills/{bid}/claims")
def claims(bid: str, c: ClaimsIn):
    bill = _bill_or_404(bid)
    if c.person_id not in {p["id"] for p in bill["people"]}:
        raise HTTPException(400, "unknown person")
    db.set_claims(bid, c.person_id, c.item_ids)
    return read(bid)


# ---- frontend (built React app) ----
if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = (STATIC / path).resolve()
        if path and f.is_file() and f.is_relative_to(STATIC.resolve()):
            return FileResponse(f)
        return FileResponse(STATIC / "index.html")
