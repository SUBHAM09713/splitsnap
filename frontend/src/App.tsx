import { useEffect, useState } from "react";
import Home from "./Home";
import BillPage from "./BillPage";

function route() {
  const m = window.location.pathname.match(/^\/b\/([\w-]+)/);
  return m ? m[1] : null;
}

export default function App() {
  const [billId, setBillId] = useState<string | null>(route());

  useEffect(() => {
    const onPop = () => setBillId(route());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const open = (id: string) => {
    window.history.pushState({}, "", `/b/${id}`);
    setBillId(id);
  };

  return (
    <div className="app">
      <header className="top">
        <a href="/" className="brand" onClick={(e) => { e.preventDefault(); window.history.pushState({}, "", "/"); setBillId(null); }}>
          <span className="logo">🧾</span> SplitSnap
        </a>
        <a className="gh" href="https://github.com/SUBHAM09713/splitsnap" target="_blank" rel="noreferrer">GitHub</a>
      </header>
      {billId ? <BillPage id={billId} /> : <Home onOpen={open} />}
    </div>
  );
}
