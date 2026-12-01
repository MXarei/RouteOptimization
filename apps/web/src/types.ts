export type Mode = "driver" | "passenger" | "destination";

export interface Point {
  id: string;
  lat: number;
  lng: number;
}

export interface LatLng {
  lat: number;
  lng: number;
}

export interface RouteStop {
  kind: "driver" | "passenger" | "destination";
  id: string | null;
  lat: number;
  lng: number;
}

export interface DriverRoute {
  driver_id: string;
  passenger_ids: string[];
  stops: RouteStop[];
  distance_m: number;
  /** Road-following polyline from OSRM; falls back to stops if empty */
  path?: LatLng[];
  path_is_road?: boolean;
}

export interface OptimizeMetrics {
  total_distance_m: number;
  mean_distance_m: number;
  max_distance_m: number;
  near_k_used: number;
  solve_time_sec: number;
  full_coverage: boolean;
  exactly_3_per_driver: boolean;
  distance_source: "osrm" | "approximate";
  approximate: boolean;
  road_geometry?: boolean;
}

export interface OptimizeResponse {
  routes: DriverRoute[];
  metrics: OptimizeMetrics;
  status: "ok" | "infeasible";
  message?: string | null;
}

/** مرکز پیش‌فرض نقشه: اصفهان */
export const ISFAHAN_CENTER: LatLng = { lat: 32.6546, lng: 51.6680 };

export const ROUTE_COLORS = [
  "#0d9488",
  "#f59e0b",
  "#3b82f6",
  "#ec4899",
  "#8b5cf6",
  "#22c55e",
  "#ef4444",
  "#06b6d4",
];
