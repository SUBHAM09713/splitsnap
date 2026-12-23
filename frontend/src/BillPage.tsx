import { useCallback, useEffect, useMemo, useState } from "react";
import { api, Bill, Item } from "./api";
import { colorFor, fmt, initials, parseInput } from "./money";

const meKey = (id: string) => `splitsnap:${id}:me`;
function loadMe(id: string): string | null {
  try { return localStorage.getItem(meKey(id)); } catch { return null; }
}
function saveMe(id: string, pid: string) {
  try { localStorage.setItem(meKey(id), pid); } catch {}
}

export default function BillPage({ id }: { id: string }) {
  const [bill, setBill] = useState<Bill | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [me, setMe] = useState<string | null>(loadMe(id));
  const [name, setName] = useState("");
  const [editing, setEditing] = useState(false);
  const [showPhoto, setShowPhoto] = useState(false);
  const [copied, setCopied] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setBill(await api.get(id));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  // friends are tapping on their own phones: poll for their changes
  useEffect(() => {
    refresh();
    const t = setInterval(() => { if (!document.hidden && !editing) refresh(); }, 3000);
    return () => clearInterval(t);
  }, [refresh, editing]);

  const people = bill?.people ?? [];
  const index = useMemo(() => Object.fromEntries(people.map((p, i) => [p.id, i])), [people]);
  const nameOf = (pid: string) => people.find((p) => p.id === pid)?.name ?? "?";
  const meKnown = me && people.some((p) => p.id === me);

  if (error && !bill) return <main className="center"><p className="error">{error}</p></main>;
  if (!bill) return <main className="center"><div className="spinner" /></main>;
  const d = bill.decimals;

  const join = async () => {
    if (!name.trim()) return;
    const r = await api.join(id, name.trim());
    saveMe(id, r.person_id);
    setMe(r.person_id);
    setBill(r.bill);
  };

  const toggle = async (item: Item) => {
    if (!meKnown || editing) return;
    const mine = bill.items.filter((i) => i.claimed_by.includes(me!)).map((i) => i.id);
    const next = mine.includes(item.id) ? mine.filter((x) => x !== item.id) : [...mine, item.id];
    // optimistic update so the tap feels instant
    setBill({ ...bill, items: bill.items.map((i) => i.id !== item.id ? i : {
      ...i, claimed_by: i.claimed_by.includes(me!) ? i.claimed_by.filter((p) => p !== me) : [...i.claimed_by, me!] }) });
    setBill(await api.claims(id, me!, next));
  };

  const share = async () => {
    const url = window.location.href;
    if (navigator.share) {
      try { await navigator.share({ title: `Split: ${bill.title}`, text: "Tap what you had:", url }); return; } catch {}
    }
    await navigator.clipboard?.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const itemsSum = bill.items.reduce((s, i) => s + i.price, 0);
  const extras = bill.total !== null ? bill.total - itemsSum : 0;
  const consistent = bill.total !== null && Math.abs(extras - (bill.parse.tax ?? 0) - (bill.parse.service ?? 0) + (bill.parse.discount ?? 0)) <= 10 ** d;
  const scanned = bill.has_image;

  return (
    <main className="bill">
      <div className="bill-head">
        <div>
          <h2>{bill.title}</h2>
          <p className="muted">
            {bill.items.length} items · total {fmt(bill.total ?? itemsSum, d)}
            {bill.parse.seconds !== undefined && <> · read in {bill.parse.seconds}s</>}
          </p>
        </div>
        <button className="primary small" onClick={share}>{copied ? "Link copied ✓" : "Share link"}</button>
      </div>

      {scanned && (
        <div className={`check ${consistent ? "ok" : "warn"}`}>
          {consistent ? (
            <>✓ Items plus tax and service add up to the printed total, so the reading looks right.</>
          ) : (
            <>⚠ The items don't add up to the total ({fmt(itemsSum, d)} in items vs {fmt(bill.total ?? 0, d)} printed). Check the lines against the photo and fix any that are wrong.</>
          )}
          <button className="link" onClick={() => setShowPhoto(!showPhoto)}>{showPhoto ? "Hide photo" : "Show photo"}</button>
        </div>
      )}
      {showPhoto && <img className="photo" src={`/api/bills/${id}/image`} alt="Scanned bill" />}

      {!meKnown && (
        <div className="card join">
          <label>Who are you?</label>
          <div className="row">
            <input autoFocus placeholder="Your name" value={name} maxLength={30}
              onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && join()} />
            <button className="primary small" onClick={join} disabled={!name.trim()}>Join</button>
          </div>
          {people.length > 0 && <p className="muted small">Already here: {people.map((p) => p.name).join(", ")}</p>}
        </div>
      )}

      <div className="layout">
        <section className="card items">
          <div className="section-head">
            <h3>{editing ? "Fix the items" : meKnown ? "Tap what you had" : "Items"}</h3>
            <button className="link" onClick={() => setEditing(!editing)}>{editing ? "Done" : "Edit"}</button>
          </div>
          {editing ? (
            <ItemEditor bill={bill} onSave={async (items, total) => {
              let b = await api.items(id, items);
              if (total !== bill.total) b = await api.patch(id, { total });
              setBill(b);
              setEditing(false);
            }} />
          ) : (
            <ul>
              {bill.items.map((it) => {
                const mine = !!me && it.claimed_by.includes(me);
                const unclaimed = it.claimed_by.length === 0;
                return (
                  <li key={it.id} className={`item ${mine ? "mine" : ""} ${meKnown ? "tappable" : ""}`} onClick={() => toggle(it)}>
                    <div className="item-main">
                      <span className="item-name">{it.qty > 1 && <span className="qty">{it.qty}×</span>}{it.name}</span>
                      <span className="item-price">{fmt(it.price, d)}</span>
                    </div>
                    <div className="who">
                      {unclaimed ? <span className="muted small">nobody yet</span> :
                        it.claimed_by.map((p) => (
                          <span key={p} className="dot" style={{ background: colorFor(index[p] ?? 0) }} title={nameOf(p)}>{initials(nameOf(p))}</span>
                        ))}
                      {it.claimed_by.length > 1 && <span className="muted small">each {fmt(Math.round(it.price / it.claimed_by.length), d)}</span>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {!editing && (
            <div className="totals">
              <div><span>Items</span><span>{fmt(itemsSum, d)}</span></div>
              {extras !== 0 && <div><span>Tax, service &amp; discounts</span><span>{fmt(extras, d)}</span></div>}
              <TipRow bill={bill} onChange={async (tip) => setBill(await api.patch(id, { tip }))} />
              <div className="grand"><span>To pay</span><span>{fmt(bill.split.total, d)}</span></div>
            </div>
          )}
        </section>

        <section className="card summary">
          <h3>Who owes what</h3>
          {people.length === 0 ? <p className="muted">Join and share the link. Amounts appear as people tap their dishes.</p> : (
            <>
              <ul className="shares">
                {people.map((p, i) => {
                  const s = bill.split.people[p.id];
                  return (
                    <li key={p.id}>
                      <span className="dot" style={{ background: colorFor(i) }}>{initials(p.name)}</span>
                      <span className="pname">{p.name}{p.id === me && <span className="you">you</span>}</span>
                      <span className="pamt">
                        {fmt(s?.total ?? 0, d)}
                        <small>{fmt(s?.food ?? 0, d)} food + {fmt(s?.extras ?? 0, d)} extras</small>
                      </span>
                    </li>
                  );
                })}
              </ul>
              {bill.split.unclaimed.length > 0 && (
                <p className="warn-text">⚠ {bill.split.unclaimed.length} item{bill.split.unclaimed.length > 1 ? "s" : ""} not tapped yet, split between everyone for now.</p>
              )}
              <div className="payer">
                <label>Who paid the bill?</label>
                <select value={bill.payer ?? ""} onChange={async (e) => setBill(await api.patch(id, { payer: e.target.value }))}>
                  {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </div>
              <h4>Settle up</h4>
              {bill.transfers.length === 0 ? <p className="muted">Nothing to settle yet.</p> : (
                <ul className="transfers">
                  {bill.transfers.map((t, k) => (
                    <li key={k}><b>{nameOf(t.from)}</b> pays <b>{nameOf(t.to)}</b><span>{fmt(t.amount, d)}</span></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      </div>
    </main>
  );
}

function TipRow({ bill, onChange }: { bill: Bill; onChange: (tip: number) => void }) {
  const base = bill.total ?? bill.items.reduce((s, i) => s + i.price, 0);
  const options = [0, 5, 10];
  return (
    <div className="tip">
      <span>Tip</span>
      <span className="chips">
        {options.map((pct) => {
          const v = Math.round((base * pct) / 100);
          return (
            <button key={pct} className={`chip ${bill.tip === v ? "on" : ""}`} onClick={() => onChange(v)}>
              {pct === 0 ? "None" : `${pct}%`}
            </button>
          );
        })}
        <span className="tipamt">{fmt(bill.tip, bill.decimals)}</span>
      </span>
    </div>
  );
}

function ItemEditor({ bill, onSave }: { bill: Bill; onSave: (items: Partial<Item>[], total: number | null) => void }) {
  const d = bill.decimals;
  const toText = (m: number) => (m / 10 ** d).toFixed(d);
  const [rows, setRows] = useState(bill.items.map((i) => ({ id: i.id as string | undefined, name: i.name, qty: i.qty, price: toText(i.price) })));
  const [total, setTotal] = useState(bill.total !== null ? toText(bill.total) : "");
  const valid = rows.every((r) => r.name.trim() && parseInput(r.price, d) !== null) && rows.length > 0;
  const set = (k: number, patch: Partial<(typeof rows)[number]>) => setRows(rows.map((r, j) => (j === k ? { ...r, ...patch } : r)));
  return (
    <div className="editor">
      {rows.map((r, k) => (
        <div className="row" key={r.id ?? `new${k}`}>
          <input value={r.name} onChange={(e) => set(k, { name: e.target.value })} />
          <input className="price" inputMode="decimal" value={r.price} onChange={(e) => set(k, { price: e.target.value })} />
          <button className="icon" aria-label="Remove item" onClick={() => setRows(rows.filter((_, j) => j !== k))}>✕</button>
        </div>
      ))}
      <button className="ghost small" onClick={() => setRows([...rows, { id: undefined, name: "", qty: 1, price: "" }])}>+ Add item</button>
      <div className="row total-edit">
        <label>Printed total</label>
        <input className="price" inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} />
      </div>
      <button className="primary small" disabled={!valid}
        onClick={() => onSave(rows.map((r) => ({ id: r.id, name: r.name.trim(), qty: r.qty, price: parseInput(r.price, d)! })),
          total.trim() ? parseInput(total, d) : null)}>
        Save changes
      </button>
    </div>
  );
}
