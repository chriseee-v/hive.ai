import { expect, it } from "vitest";
import { ledColorRequest, normalizeHex } from "./led-color";
it("outputs the selected six-digit hex to the LED backend", () => {
  expect(ledColorRequest("#12ABEF", true)).toEqual({ op: "color", color: "12abef", grb: true });
});
it("rejects invalid colors rather than sending them", () => {
  expect(normalizeHex("xyz")).toBeNull();
  expect(() => ledColorRequest("123", false)).toThrow();
});