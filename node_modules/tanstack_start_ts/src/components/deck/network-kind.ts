export type NetworkKind = "machine" | "server" | "mcp";

// Classification changes presentation only; never infer presence or create nodes.
export function networkKind(kind?: string): NetworkKind {
  const value = (kind ?? "").toLowerCase();
  if (value.includes("mcp")) return "mcp";
  if (value === "server" || value === "host" || value === "ec2" || value === "backend") return "server";
  return "machine";
}