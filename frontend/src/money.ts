/** Integer minor units (paise) <-> what people type and read. */
export function fmt(minor: number, decimals = 2): string {
  const v = minor / 10 ** decimals;
  return "₹" + v.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

/** "1,250.5" -> 125050. Returns null for anything that isn't a number. */
export function parseInput(text: string, decimals = 2): number | null {
  const s = text.replace(/[₹,\s]/g, "").replace(/^rs\.?/i, "");
  if (!/^-?\d*(\.\d*)?$/.test(s) || s === "" || s === "." || s === "-") return null;
  return Math.round(parseFloat(s) * 10 ** decimals);
}

const COLORS = ["#e4572e", "#2e86ab", "#76b041", "#f3a712", "#a23b72", "#3b8ea5", "#c05746", "#6c5b7b"];
export const colorFor = (i: number) => COLORS[i % COLORS.length];
export const initials = (name: string) =>
  name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("") || "?";
