export type Mode = "driver" | "passenger" | "destination";

/** ناوگان جدا: تاکسی (VRP) یا اتوبوس (ایستگاه) */
export type FleetMode = "taxi" | "bus";

/** ظرفیت هر اتوبوس */
export const BUS_CAPACITY = 44;

/** رفت: به محل کار | برگشت: به منزل */
export type TripDirection = "to_work" | "to_home";

/** خودرو/مسافر در کدام مسیر شرکت می‌کند */
export type TripLegs = "to_work" | "to_home" | "both";

/** ساعت حرکت مسیر برگشت */
export type DepartHour = 16 | 18;

/** کیفیت حل: سریع / متعادل / دقیق / فوق‌دقیق */
export type QualityMode = "fast" | "balanced" | "precise" | "ultra";

export const QUALITY_OPTIONS: {
  id: QualityMode;
  label: string;
  hint: string;
}[] = [
  { id: "fast", label: "سریع", hint: "حدود ۱۵–۳۰ ثانیه" },
  { id: "balanced", label: "متعادل", hint: "حدود ۴۵–۷۵ ثانیه" },
  { id: "precise", label: "دقیق", hint: "حدود ۲–۳ دقیقه" },
  {
    id: "ultra",
    label: "فوق‌دقیق",
    hint: "بهترین ممکن — حداکثر حدود ۳۰ دقیقه؛ Near باز است",
  },
];

export const TRIP_LEGS_OPTIONS: {
  id: TripLegs;
  label: string;
}[] = [
  { id: "to_work", label: "فقط رفت" },
  { id: "to_home", label: "فقط برگشت" },
  { id: "both", label: "هر دو" },
];

export interface Point {
  id: string;
  lat: number;
  lng: number;
  /** نام نمایشی قابل جستجو */
  name?: string | null;
  /** رفت / برگشت / هر دو — پیش‌فرض both برای دادهٔ قدیمی */
  trip_legs?: TripLegs | null;
  /** ساعت حرکت برگشت (۱۶ یا ۱۸) اگر در برگشت شرکت کند */
  depart_hour?: DepartHour | null;
}

export interface LatLng {
  lat: number;
  lng: number;
}

export interface RouteStop {
  kind: "driver" | "passenger" | "destination" | "station";
  id: string | null;
  lat: number;
  lng: number;
}

export type LandmarkKind =
  | "roundabout"
  | "four_way"
  | "traffic_signal"
  | "named_place"
  | "arterial"
  | "none";

export interface BusStation {
  id: string;
  lat: number;
  lng: number;
  passenger_ids: string[];
  bus_id?: string | null;
  on_arterial?: boolean;
  landmark_kind?: LandmarkKind;
}

export interface DriverRoute {
  driver_id: string;
  passenger_ids: string[];
  stops: RouteStop[];
  distance_m: number;
  /** Road-following polyline from OSRM; falls back to stops if empty */
  path?: LatLng[];
  path_is_road?: boolean;
  depart_hour?: DepartHour | null;
}

/** کلید یکتا برای مسیر (در برگشت یک راننده دو نوبت ۱۶/۱۸ دارد) */
export function routeKey(r: Pick<DriverRoute, "driver_id" | "depart_hour">): string {
  return r.depart_hour != null ? `${r.driver_id}@${r.depart_hour}` : r.driver_id;
}

export function pointLabel(p: Pick<Point, "id" | "name">): string {
  const n = (p.name ?? "").trim();
  return n || p.id;
}

export function participatesIn(
  legs: TripLegs | null | undefined,
  direction: TripDirection,
): boolean {
  const l = legs ?? "both";
  return l === "both" || l === direction;
}

export function needsDepartHour(legs: TripLegs | null | undefined): boolean {
  const l = legs ?? "both";
  return l === "to_home" || l === "both";
}

export function tripLegsLabel(legs: TripLegs | null | undefined): string {
  const l = legs ?? "both";
  return TRIP_LEGS_OPTIONS.find((o) => o.id === l)?.label ?? l;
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
  direction?: TripDirection;
}

export interface OptimizeResponse {
  routes: DriverRoute[];
  metrics: OptimizeMetrics;
  status: "ok" | "infeasible";
  message?: string | null;
}

export interface BusOptimizeMetrics {
  total_distance_m: number;
  mean_distance_m: number;
  max_distance_m: number;
  station_count: number;
  buses_used: number;
  solve_time_sec: number;
  full_coverage: boolean;
  capacity: number;
  distance_source: "osrm" | "arterial" | "approximate";
  approximate: boolean;
  road_geometry?: boolean;
  /** همهٔ ایستگاه‌ها روی شبکهٔ جاده snap شده‌اند */
  stations_snapped?: boolean;
  stations_locked?: boolean;
}

export interface BusOptimizeResponse {
  routes: DriverRoute[];
  stations: BusStation[];
  metrics: BusOptimizeMetrics;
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
