export function normalizeHex(value: string): string | null {
  const color = value.trim().replace(/^#/, "");
  return /^[a-f0-9]{6}$/i.test(color) ? color.toUpperCase() : null;
}
export function ledColorRequest(value: string, grb: boolean) {
  const color = normalizeHex(value);
  if (!color) throw new Error("Enter a six-digit hex color");
  return { op: "color", color: color.toLowerCase(), grb };
}