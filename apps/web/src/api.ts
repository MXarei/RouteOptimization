import type { LatLng, OptimizeResponse, Point } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

export async function optimizeRoutes(
  drivers: Point[],
  passengers: Point[],
  destination: LatLng,
): Promise<OptimizeResponse> {
  const res = await fetch(`${API_BASE}/optimize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ drivers, passengers, destination }),
  });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = JSON.stringify(body.detail ?? body);
    } catch {
      /* ignore */
    }
    throw new Error(`Optimize failed (${res.status}): ${detail}`);
  }

  return res.json() as Promise<OptimizeResponse>;
}
