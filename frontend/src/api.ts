export type Item = { id: string; name: string; qty: number; price: number; claimed_by: string[] };
export type Person = { id: string; name: string };
export type Share = { food: number; extras: number; total: number };
export type Bill = {
  id: string;
  title: string;
  decimals: number;
  total: number | null;
  tip: number;
  payer: string | null;
  has_image: boolean;
  parse: { consistent?: boolean; items_sum?: number; tax?: number; service?: number; discount?: number; seconds?: number };
  items: Item[];
  people: Person[];
  split: { people: Record<string, Share>; unclaimed: string[]; extras: number; total: number };
  transfers: { from: string; to: string; amount: number }[];
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    ...init,
    headers: init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" },
  });
  if (!r.ok) {
    let msg = `Something went wrong (${r.status})`;
    try {
      const j = await r.json();
      if (typeof j.detail === "string") msg = j.detail;
    } catch {}
    throw new Error(msg);
  }
  return r.json();
}

export const api = {
  scan: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return call<{ id: string }>("/api/bills/scan", { method: "POST", body: fd });
  },
  demo: () => call<{ id: string }>("/api/bills/demo", { method: "POST" }),
  create: (items: { name: string; price: number }[], title: string, total: number | null) =>
    call<{ id: string }>("/api/bills", { method: "POST", body: JSON.stringify({ items, title, total }) }),
  get: (id: string) => call<Bill>(`/api/bills/${id}`),
  patch: (id: string, body: Partial<Pick<Bill, "title" | "total" | "tip" | "payer">>) =>
    call<Bill>(`/api/bills/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  items: (id: string, items: Partial<Item>[]) =>
    call<Bill>(`/api/bills/${id}/items`, { method: "PUT", body: JSON.stringify(items) }),
  join: (id: string, name: string) =>
    call<{ person_id: string; bill: Bill }>(`/api/bills/${id}/people`, { method: "POST", body: JSON.stringify({ name }) }),
  claims: (id: string, person_id: string, item_ids: string[]) =>
    call<Bill>(`/api/bills/${id}/claims`, { method: "PUT", body: JSON.stringify({ person_id, item_ids }) }),
};
