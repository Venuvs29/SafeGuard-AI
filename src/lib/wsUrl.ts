/**
 * Pure helper for constructing backend camera WebSocket URLs.
 * Converts HTTP -> WS and HTTPS -> WSS while preserving configured API path prefixes.
 */
export function buildCameraWsUrl(
  apiBase: string,
  cameraId: number,
  location?: { protocol: string; host: string },
  ticket?: string,
): string {
  const cleanedBase = (apiBase || "/api").trim().replace(/\/+$/, "");
  let wsBase: string;

  if (/^https?:\/\//i.test(cleanedBase)) {
    const parsed = new URL(cleanedBase);
    const wsProtocol = parsed.protocol.toLowerCase() === "https:" ? "wss:" : "ws:";
    const basePath = parsed.pathname.replace(/\/+$/, "");
    wsBase = `${wsProtocol}//${parsed.host}${basePath}`;
  } else {
    const proto = location?.protocol === "https:" ? "wss:" : "ws:";
    const host = location?.host ?? "localhost";
    const relPath = cleanedBase.startsWith("/") ? cleanedBase : `/${cleanedBase}`;
    wsBase = `${proto}//${host}${relPath}`;
  }

  const url = `${wsBase}/ws/cameras/${cameraId}`;
  if (ticket && ticket.trim()) {
    return `${url}?ticket=${encodeURIComponent(ticket.trim())}`;
  }
  return url;
}
