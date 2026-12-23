import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITSNAP_DB", str(tmp_path / "t.db"))
    from app import db, main
    importlib.reload(db)
    importlib.reload(main)
    return TestClient(main.app)


def test_full_flow(client):
    r = client.post("/api/bills", json={"title": "Lunch", "total": 1100, "items": [
        {"name": "Thali", "price": 600}, {"name": "Chai", "price": 400}]})
    bid = r.json()["id"]
    a = client.post(f"/api/bills/{bid}/people", json={"name": "Asha"}).json()
    b = client.post(f"/api/bills/{bid}/people", json={"name": "Ravi"}).json()
    bill = b["bill"]
    thali, chai = (i["id"] for i in bill["items"])
    client.put(f"/api/bills/{bid}/claims", json={"person_id": a["person_id"], "item_ids": [thali]})
    bill = client.put(f"/api/bills/{bid}/claims", json={"person_id": b["person_id"], "item_ids": [chai, "bogus"]}).json()
    people = bill["split"]["people"]
    assert people[a["person_id"]]["total"] == 660 and people[b["person_id"]]["total"] == 440
    # first to join paid by default, so Ravi pays Asha
    assert bill["transfers"] == [{"from": b["person_id"], "to": a["person_id"], "amount": 440}]
    bill = client.patch(f"/api/bills/{bid}", json={"tip": 100, "payer": b["person_id"]}).json()
    assert bill["transfers"] == [{"from": a["person_id"], "to": b["person_id"], "amount": 720}]


def test_edit_items_keeps_claims(client):
    bid = client.post("/api/bills", json={"items": [{"name": "Dosa", "price": 150}]}).json()["id"]
    pid = client.post(f"/api/bills/{bid}/people", json={"name": "Me"}).json()["person_id"]
    item = client.get(f"/api/bills/{bid}").json()["items"][0]
    client.put(f"/api/bills/{bid}/claims", json={"person_id": pid, "item_ids": [item["id"]]})
    bill = client.put(f"/api/bills/{bid}/items", json=[{"id": item["id"], "name": "Masala Dosa", "price": 170},
                                                     {"name": "Coffee", "price": 60}]).json()
    assert bill["items"][0]["claimed_by"] == [pid] and bill["items"][0]["name"] == "Masala Dosa"
    assert len(bill["items"]) == 2


def test_errors(client):
    assert client.get("/api/bills/nope").status_code == 404
    assert client.post("/api/bills", json={"items": []}).status_code == 422
    bid = client.post("/api/bills", json={"items": [{"name": "x", "price": 1}]}).json()["id"]
    assert client.patch(f"/api/bills/{bid}", json={"payer": "stranger"}).status_code == 400
    assert client.put(f"/api/bills/{bid}/claims", json={"person_id": "ghost", "item_ids": []}).status_code == 400
