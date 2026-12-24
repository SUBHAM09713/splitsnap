import { useRef, useState } from "react";
import { api } from "./api";
import { parseInput } from "./money";

export default function Home({ onOpen }: { onOpen: (id: string) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [rows, setRows] = useState([{ name: "", price: "" }, { name: "", price: "" }]);
  const file = useRef<HTMLInputElement>(null);

  const run = async (label: string, fn: () => Promise<{ id: string }>) => {
    setBusy(label);
    setError(null);
    try {
      onOpen((await fn()).id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const typed = rows
    .map((r) => ({ name: r.name.trim(), price: parseInput(r.price) }))
    .filter((r): r is { name: string; price: number } => !!r.name && r.price !== null);

  return (
    <main className="home">
      <section className="hero">
        <h1>
          Snap the bill.<br />
          <em>Everyone taps what they ate.</em>
        </h1>
        <p className="lede">
          SplitSnap reads every line of a restaurant bill from a photo, then gives you a link to share.
          Friends tap their dishes and the app works out who owes whom. Tax and service charge follow what each person ate, so it's fair to the paisa.
        </p>
        <div className="cta">
          <button className="primary" disabled={!!busy} onClick={() => file.current?.click()}>
            {busy === "scan" ? "Reading the bill…" : "📷  Scan a bill"}
          </button>
          <button className="ghost" disabled={!!busy} onClick={() => run("demo", api.demo)}>
            {busy === "demo" ? "Reading the sample…" : "Try a sample bill"}
          </button>
          <input
            ref={file}
            type="file"
            accept="image/*"
            capture="environment"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) run("scan", () => api.scan(f));
              e.target.value = "";
            }}
          />
        </div>
        {busy && busy !== "manual" && (
          <p className="muted small">The demo runs on a free server with a tenth of a CPU, so reading a bill can take a minute. On a laptop it takes about 2 seconds.</p>
        )}
        {error && <p className="error">{error}</p>}
        <button className="link" onClick={() => setManual(!manual)}>
          {manual ? "Hide" : "No photo? Type the items instead"}
        </button>
      </section>

      {manual && (
        <section className="card manual">
          {rows.map((r, i) => (
            <div className="row" key={i}>
              <input placeholder="Item" value={r.name}
                onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
              <input placeholder="₹" inputMode="decimal" className="price" value={r.price}
                onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, price: e.target.value } : x)))} />
            </div>
          ))}
          <div className="row end">
            <button className="ghost small" onClick={() => setRows([...rows, { name: "", price: "" }])}>+ Add item</button>
            <button className="primary small" disabled={!typed.length || !!busy}
              onClick={() => run("manual", () => api.create(typed, "Dinner", null))}>
              Create bill
            </button>
          </div>
        </section>
      )}

      <section className="how">
        <div><b>1</b><span>Photo in. OCR finds every dish and price, plus the tax and the total.</span></div>
        <div><b>2</b><span>It checks that the lines add up to the printed total, so you know whether to trust the reading.</span></div>
        <div><b>3</b><span>Share the link. Each person taps their dishes, and shared dishes split between whoever tapped them.</span></div>
        <div><b>4</b><span>Get the fewest payments that settle everyone up.</span></div>
      </section>
    </main>
  );
}
