import { describe, expect, it } from "vitest";
import { fmt, initials, parseInput } from "./money";

describe("money", () => {
  it("formats paise as rupees", () => {
    expect(fmt(123456)).toBe("₹1,234.56");
    expect(fmt(12345678)).toBe("₹1,23,456.78"); // Indian grouping
  });
  it("parses what people type", () => {
    expect(parseInput("1,250.5")).toBe(125050);
    expect(parseInput("₹ 99")).toBe(9900);
    expect(parseInput("abc")).toBeNull();
    expect(parseInput("")).toBeNull();
  });
  it("makes initials", () => {
    expect(initials("asha rao")).toBe("AR");
    expect(initials("  ")).toBe("?");
  });
});
