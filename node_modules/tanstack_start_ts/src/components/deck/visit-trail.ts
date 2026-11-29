import { useEffect, useRef } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

/** Batches the deck tabs this device opens and sends them to the audit visit trail. */
export function useVisitTrail(route: string) {
  const queue = useRef<[number, string][]>([]);
  const sent = useRef(0);
  useEffect(() => {
    queue.current.push([Math.round(Date.now() / 1000), `#${route.toLowerCase()}`]);
    const flush = (beacon = false) => {
      if (!queue.current.length) return;
      const body = JSON.stringify({ routes: queue.current.splice(0, 60) });
      sent.current = Date.now();
      try {
        if (
          beacon &&
          navigator.sendBeacon?.(
            `${API}/api/audit/visits`,
            new Blob([body], { type: "application/json" }),
          )
        )
          return;
      } catch {
        // fall through to fetch
      }
      void fetch(`${API}/api/audit/visits`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive: true,
      }).catch(() => {});
    };
    const timer = window.setInterval(() => {
      if (queue.current.length && Date.now() - sent.current >= 60000) flush(false);
    }, 15000);
    const hide = () => {
      if (document.hidden) flush(true);
    };
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", () => flush(true));
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", hide);
    };
  }, [route]);
}
