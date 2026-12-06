import type { SavedBusScenario, SavedScenario } from "./storage";
import type {
  BusOptimizeResponse,
  BusStation,
  LatLng,
  OptimizeResponse,
  Point,
  QualityMode,
  TripDirection,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

/** فراخوانی API بهینه‌سازی — سمت سرور می‌رود سراغ run_optimize */
export async function optimizeRoutes(
  drivers: Point[],
  passengers: Point[],
  destination: LatLng,
  quality: QualityMode = "balanced",
  direction: TripDirection = "to_work",
): Promise<OptimizeResponse> {
  const res = await fetch(`${API_BASE}/optimize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      drivers,
      passengers,
      destination,
      quality,
      direction,
    }),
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

/** بهینه‌سازی اتوبوس: خوشه + ایستگاه + تخصیص */
export async function optimizeBusRoutes(
  buses: Point[],
  passengers: Point[],
  destination: LatLng,
  opts?: { resetStations?: boolean; stations?: BusStation[] },
): Promise<BusOptimizeResponse> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/optimize-bus`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        buses,
        passengers,
        destination,
        reset_stations: opts?.resetStations ?? false,
        stations: opts?.resetStations ? [] : (opts?.stations ?? []),
      }),
    });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    throw new Error(
      `ارتباط با سرور قطع شد (${msg}). معمولاً یعنی محاسبات خیلی طول کشیده یا API ری‌استارت شده. دوباره تلاش کنید؛ دموی بزرگ ممکن است چند دقیقه طول بکشد.`,
    );
  }

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = JSON.stringify(body.detail ?? body);
    } catch {
      /* ignore */
    }
    throw new Error(`Bus optimize failed (${res.status}): ${detail}`);
  }

  return res.json() as Promise<BusOptimizeResponse>;
}

export async function fetchRouteGeometry(
  stops: LatLng[],
): Promise<{ path: LatLng[]; path_is_road: boolean }> {
  const res = await fetch(`${API_BASE}/route-geometry`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stops }),
  });
  if (!res.ok) {
    return { path: stops, path_is_road: false };
  }
  return res.json() as Promise<{ path: LatLng[]; path_is_road: boolean }>;
}

export async function loadScenarioFromApi(
  direction: TripDirection = "to_work",
): Promise<SavedScenario | null> {
  try {
    const res = await fetch(
      `${API_BASE}/scenario?direction=${encodeURIComponent(direction)}`,
    );
    if (!res.ok) return null;
    const data = (await res.json()) as SavedScenario;
    return {
      drivers: data.drivers ?? [],
      passengers: data.passengers ?? [],
      destination: data.destination ?? null,
      routes: data.routes ?? [],
      metrics: data.metrics ?? null,
      direction: (data as SavedScenario).direction ?? direction,
    };
  } catch {
    return null;
  }
}

export async function fetchHealth(): Promise<{
  database: boolean;
  schema?: string;
  scenario?: { drivers: number; passengers: number; routes: number };
} | null> {
  try {
    const res = await fetch(`${API_BASE}/health`);
    if (!res.ok) return null;
    return (await res.json()) as {
      database: boolean;
      schema?: string;
      scenario?: { drivers: number; passengers: number; routes: number };
    };
  } catch {
    return null;
  }
}

export async function saveScenarioToApi(
  scenario: SavedScenario,
): Promise<{ ok: boolean; detail?: string }> {
  try {
    // مسیر کامل جاده را روی سرور نگه می‌داریم؛ اگر خیلی بزرگ بود stops کافی است
    const res = await fetch(`${API_BASE}/scenario`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(scenario),
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = JSON.stringify(body.detail ?? body);
      } catch {
        /* ignore */
      }
      return { ok: false, detail };
    }
    return { ok: true };
  } catch (e) {
    return {
      ok: false,
      detail: e instanceof Error ? e.message : String(e),
    };
  }
}

export async function clearScenarioOnApi(
  direction: TripDirection = "to_work",
): Promise<void> {
  try {
    await fetch(
      `${API_BASE}/scenario?direction=${encodeURIComponent(direction)}`,
      { method: "DELETE" },
    );
  } catch {
    /* ignore */
  }
}

export async function loadBusScenarioFromApi(): Promise<SavedBusScenario | null> {
  try {
    const res = await fetch(`${API_BASE}/scenario-bus`);
    if (!res.ok) return null;
    const data = (await res.json()) as SavedBusScenario;
    return {
      buses: data.buses ?? [],
      passengers: data.passengers ?? [],
      destination: data.destination ?? null,
      routes: data.routes ?? [],
      stations: data.stations ?? [],
      metrics: data.metrics ?? null,
    };
  } catch {
    return null;
  }
}

export async function saveBusScenarioToApi(
  scenario: SavedBusScenario,
): Promise<{ ok: boolean; detail?: string }> {
  try {
    const res = await fetch(`${API_BASE}/scenario-bus`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(scenario),
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = JSON.stringify(body.detail ?? body);
      } catch {
        /* ignore */
      }
      return { ok: false, detail };
    }
    return { ok: true };
  } catch (e) {
    return {
      ok: false,
      detail: e instanceof Error ? e.message : String(e),
    };
  }
}

export async function clearBusScenarioOnApi(): Promise<void> {
  try {
    await fetch(`${API_BASE}/scenario-bus`, { method: "DELETE" });
  } catch {
    /* ignore */
  }
}
