/**
 * Use the local FastAPI port during development, but keep public/mobile traffic
 * on the same origin so it goes through the authenticated deck gateway.
 */
export function commandCentreApi(): string {
  if (typeof window === "undefined") {
    return import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001";
  }

  const configured = import.meta.env["VITE_COMMAND_CENTRE_API"];
  if (configured) return configured;

  // The Vite/TanStack dev server runs on 3001/3002 and talks directly to 8001.
  // Deployed pages are served by the public gateway, which proxies /api on the
  // current origin; a phone cannot reach the private backend port directly.
  if (window.location.port === "3001" || window.location.port === "3002") {
    return `${window.location.protocol}//${window.location.hostname}:8001`;
  }
  return window.location.origin;
}
