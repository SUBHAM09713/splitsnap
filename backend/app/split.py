"""Who owes what.

Rules, chosen to match how friends actually split a bill:

* An item claimed by several people is shared equally between them.
* An item nobody claimed is shared by everyone (and the app flags it).
* Tax, service charge, tip and discounts are spread in proportion to what
  each person ate, so whoever ordered the expensive dish pays more of the
  tax on it.
* All amounts are integers (paise). Leftover paise from uneven division go
  to the people with the largest remainders, so shares always add up to
  exactly the bill total; no paisa is created or lost.
"""
from __future__ import annotations

from collections import defaultdict


def _largest_remainder(total: int, weights: dict[str, int | float]) -> dict[str, int]:
    """Split integer `total` in proportion to `weights`, summing exactly to total."""
    keys = sorted(weights)
    wsum = sum(weights[k] for k in keys)
    if not keys:
        return {}
    if wsum == 0:
        weights = {k: 1 for k in keys}
        wsum = len(keys)
    sign = -1 if total < 0 else 1
    total = abs(total)
    raw = {k: total * weights[k] / wsum for k in keys}
    out = {k: int(raw[k]) for k in keys}
    left = total - sum(out.values())
    for k in sorted(keys, key=lambda k: (-(raw[k] - out[k]), k))[:left]:
        out[k] += 1
    return {k: sign * v for k, v in out.items()}


def compute_shares(items: list[dict], people: list[str], total: int | None = None,
                   tip: int = 0) -> dict:
    """items: [{id, price, claimed_by: [person ids]}]. Returns per-person breakdown.

    `total` is the amount actually paid (the printed total). Anything between
    the item sum and the total (tax, service, minus discounts) is spread in
    proportion to food shares; `tip` is added on top the same way.
    """
    if not people:
        return {"people": {}, "unclaimed": [i["id"] for i in items], "extras": 0, "total": total or 0}
    food: dict[str, int] = defaultdict(int)
    unclaimed = []
    for it in items:
        who = [p for p in it.get("claimed_by", []) if p in people]
        if not who:
            unclaimed.append(it["id"])
            who = list(people)
        for p, amt in _largest_remainder(it["price"], {p: 1 for p in who}).items():
            food[p] += amt
    items_sum = sum(it["price"] for it in items)
    total = items_sum if total is None else total
    extras = total - items_sum + tip
    extra_share = _largest_remainder(extras, {p: food.get(p, 0) for p in people})
    result = {}
    for p in people:
        result[p] = {"food": food.get(p, 0), "extras": extra_share.get(p, 0),
                     "total": food.get(p, 0) + extra_share.get(p, 0)}
    return {"people": result, "unclaimed": unclaimed, "extras": extras,
            "total": total + tip}


def settle(owed: dict[str, int], paid: dict[str, int]) -> list[tuple[str, str, int]]:
    """Fewest-ish transfers so everyone ends up having paid their share.

    Greedy: the person owed the most is paid by the person who owes the most,
    repeatedly. Gives at most n-1 transfers, and exactly one per person when a
    single person paid the whole bill.
    """
    balance = {p: paid.get(p, 0) - owed.get(p, 0) for p in set(owed) | set(paid)}
    if sum(balance.values()) != 0:
        raise ValueError("payments don't match the bill total")
    creditors = sorted([[b, p] for p, b in balance.items() if b > 0], reverse=True)
    debtors = sorted([[-b, p] for p, b in balance.items() if b < 0], reverse=True)
    transfers = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        amt = min(debtors[i][0], creditors[j][0])
        transfers.append((debtors[i][1], creditors[j][1], amt))
        debtors[i][0] -= amt
        creditors[j][0] -= amt
        if debtors[i][0] == 0:
            i += 1
        if creditors[j][0] == 0:
            j += 1
    return transfers
