import type {
  BusOptimizeMetrics,
  BusStation,
  DriverRoute,
  LatLng,
  OptimizeMetrics,
  Point,
  TripDirection,
} from "./types";

const LOCAL_KEY = "route-optimization-scenario-v1";
const LOCAL_KEY_BUS = "route-optimization-bus-scenario-v1";

export interface SavedScenario {
  drivers: Point[];
  passengers: Point[];
  destination: LatLng | null;
  routes: DriverRoute[];
  metrics: OptimizeMetrics | null;
  direction?: TripDirection;
}

export interface SavedBusScenario {
  buses: Point[];
  passengers: Point[];
  destination: LatLng | null;
  routes: DriverRoute[];
  stations: BusStation[];
  metrics: BusOptimizeMetrics | null;
}

/** مسیر جاده‌ای OSRM خیلی بزرگ است؛ برای ذخیره فقط توقف‌ها را نگه می‌داریم (هندسه دوباره از OSRM می‌آید). */
export function slimScenarioForStorage(scenario: SavedScenario): SavedScenario {
  return {
    drivers: scenario.drivers,
    passengers: scenario.passengers,
    destination: scenario.destination,
    direction: scenario.direction ?? "to_work",
    routes: scenario.routes.map((r) => ({
      driver_id: r.driver_id,
      passenger_ids: r.passenger_ids,
      stops: r.stops,
      distance_m: r.distance_m,
      depart_hour: r.depart_hour ?? null,
      path: r.stops.map((s) => ({ lat: s.lat, lng: s.lng })),
      path_is_road: false,
    })),
    metrics: scenario.metrics
      ? { ...scenario.metrics, road_geometry: false }
      : null,
  };
}

export function loadLocalScenario(): SavedScenario | null {
  try {
    const raw = localStorage.getItem(LOCAL_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw) as SavedScenario;
    if (!Array.isArray(data.drivers) || !Array.isArray(data.passengers)) {
      return null;
    }
    return {
      drivers: data.drivers,
      passengers: data.passengers,
      destination: data.destination ?? null,
      routes: Array.isArray(data.routes) ? data.routes : [],
      metrics: data.metrics ?? null,
      direction: data.direction ?? "to_work",
    };
  } catch {
    return null;
  }
}

export function saveLocalScenario(scenario: SavedScenario): boolean {
  try {
    localStorage.setItem(
      LOCAL_KEY,
      JSON.stringify(slimScenarioForStorage(scenario)),
    );
    return true;
  } catch {
    /* quota / private mode */
    return false;
  }
}

export function clearLocalScenario(): void {
  try {
    localStorage.removeItem(LOCAL_KEY);
  } catch {
    /* ignore */
  }
}

export function slimBusScenarioForStorage(
  scenario: SavedBusScenario,
): SavedBusScenario {
  return {
    buses: scenario.buses,
    passengers: scenario.passengers,
    destination: scenario.destination,
    stations: scenario.stations,
    routes: scenario.routes.map((r) => ({
      driver_id: r.driver_id,
      passenger_ids: r.passenger_ids,
      stops: r.stops,
      distance_m: r.distance_m,
      path: r.stops.map((s) => ({ lat: s.lat, lng: s.lng })),
      path_is_road: false,
    })),
    metrics: scenario.metrics
      ? { ...scenario.metrics, road_geometry: false }
      : null,
  };
}

export function loadLocalBusScenario(): SavedBusScenario | null {
  try {
    const raw = localStorage.getItem(LOCAL_KEY_BUS);
    if (!raw) return null;
    const data = JSON.parse(raw) as SavedBusScenario;
    if (!Array.isArray(data.buses) || !Array.isArray(data.passengers)) {
      return null;
    }
    return {
      buses: data.buses,
      passengers: data.passengers,
      destination: data.destination ?? null,
      routes: Array.isArray(data.routes) ? data.routes : [],
      stations: Array.isArray(data.stations) ? data.stations : [],
      metrics: data.metrics ?? null,
    };
  } catch {
    return null;
  }
}

export function saveLocalBusScenario(scenario: SavedBusScenario): boolean {
  try {
    localStorage.setItem(
      LOCAL_KEY_BUS,
      JSON.stringify(slimBusScenarioForStorage(scenario)),
    );
    return true;
  } catch {
    return false;
  }
}

export function clearLocalBusScenario(): void {
  try {
    localStorage.removeItem(LOCAL_KEY_BUS);
  } catch {
    /* ignore */
  }
}
