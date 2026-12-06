import { useEffect, useMemo } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";
import L from "leaflet";
import type { BusStation, DriverRoute, LatLng, Mode, Point } from "../types";
import { ISFAHAN_CENTER, ROUTE_COLORS, pointLabel, routeKey } from "../types";

const DEFAULT_DRIVER = "#0d9488";
const DEFAULT_PASSENGER = "#f59e0b";
const UNASSIGNED = "#94a3b8";
const DEST_COLOR = "#ef4444";
const STATION_COLOR = "#a855f7";

const LANDMARK_FA: Record<string, string> = {
  roundabout: "میدان",
  four_way: "چهارراه",
  traffic_signal: "چراغ راهنما",
  named_place: "مکان شاخص",
  arterial: "خیابان اصلی",
};

function landmarkLabel(kind?: string | null): string {
  if (!kind || kind === "none") return "";
  return LANDMARK_FA[kind] ?? "";
}

function carIcon(color: string, label?: string) {
  const tag = label
    ? `<span style="
        position:absolute;bottom:-2px;right:-2px;
        min-width:16px;height:16px;padding:0 3px;border-radius:999px;
        background:#0f172a;color:#fff;font-size:9px;font-weight:700;
        display:flex;align-items:center;justify-content:center;
        border:1px solid #fff;font-family:Vazirmatn,Tahoma,sans-serif;
      ">${label}</span>`
    : "";
  return L.divIcon({
    className: "map-car-icon",
    html: `<div style="position:relative;width:36px;height:36px;filter:drop-shadow(0 2px 4px rgba(0,0,0,.45))">
      <svg viewBox="0 0 24 24" width="36" height="36" xmlns="http://www.w3.org/2000/svg">
        <path fill="${color}" stroke="#fff" stroke-width="1.2"
          d="M5 11.5 6.6 7.2A1.5 1.5 0 0 1 8 6.2h8a1.5 1.5 0 0 1 1.4 1l1.6 4.3H19a2 2 0 0 1 2 2V16a1 1 0 0 1-1 1h-1.1a2.5 2.5 0 0 1-4.8 0H9.9a2.5 2.5 0 0 1-4.8 0H4a1 1 0 0 1-1-1v-2.5a2 2 0 0 1 2-2h0z"/>
        <circle cx="7.5" cy="16.5" r="1.6" fill="#0f172a" stroke="#fff" stroke-width="1"/>
        <circle cx="16.5" cy="16.5" r="1.6" fill="#0f172a" stroke="#fff" stroke-width="1"/>
        <rect x="8" y="8.2" width="8" height="2.2" rx="0.6" fill="#fff" opacity=".85"/>
      </svg>
      ${tag}
    </div>`,
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    popupAnchor: [0, -16],
  });
}

function personIcon(color: string, order?: number) {
  const tag =
    order && order > 0
      ? `<span style="
          position:absolute;bottom:-1px;right:-1px;
          min-width:15px;height:15px;padding:0 3px;border-radius:999px;
          background:#0f172a;color:#fff;font-size:9px;font-weight:700;
          display:flex;align-items:center;justify-content:center;
          border:1px solid #fff;font-family:Vazirmatn,Tahoma,sans-serif;
        ">${order}</span>`
      : "";
  return L.divIcon({
    className: "map-person-icon",
    html: `<div style="position:relative;width:30px;height:30px;filter:drop-shadow(0 2px 4px rgba(0,0,0,.4))">
      <svg viewBox="0 0 24 24" width="30" height="30" xmlns="http://www.w3.org/2000/svg">
        <circle cx="12" cy="7" r="3.4" fill="${color}" stroke="#fff" stroke-width="1.4"/>
        <path fill="${color}" stroke="#fff" stroke-width="1.2" stroke-linejoin="round"
          d="M6.2 20.2v-1.4c0-3.1 2.6-5.5 5.8-5.5s5.8 2.4 5.8 5.5v1.4H6.2z"/>
      </svg>
      ${tag}
    </div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 28],
    popupAnchor: [0, -24],
  });
}

function destIcon() {
  return L.divIcon({
    className: "map-dest-icon",
    html: `<div style="position:relative;width:28px;height:28px;filter:drop-shadow(0 2px 5px rgba(0,0,0,.45))">
      <svg viewBox="0 0 24 24" width="28" height="28" xmlns="http://www.w3.org/2000/svg">
        <path fill="${DEST_COLOR}" stroke="#fff" stroke-width="1.4"
          d="M12 2.5c-3.6 0-6.5 2.8-6.5 6.3 0 4.7 6.5 12.2 6.5 12.2s6.5-7.5 6.5-12.2c0-3.5-2.9-6.3-6.5-6.3z"/>
        <circle cx="12" cy="8.7" r="2.2" fill="#fff"/>
      </svg>
    </div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 28],
    popupAnchor: [0, -24],
  });
}

function stationIcon(color: string = STATION_COLOR, label?: string) {
  const tag = label
    ? `<span style="
        position:absolute;bottom:-2px;right:-2px;
        min-width:16px;height:16px;padding:0 3px;border-radius:999px;
        background:#0f172a;color:#fff;font-size:9px;font-weight:700;
        display:flex;align-items:center;justify-content:center;
        border:1px solid #fff;font-family:Vazirmatn,Tahoma,sans-serif;
      ">${label}</span>`
    : "";
  return L.divIcon({
    className: "map-station-icon",
    html: `<div style="position:relative;width:32px;height:32px;filter:drop-shadow(0 2px 4px rgba(0,0,0,.45))">
      <svg viewBox="0 0 24 24" width="32" height="32" xmlns="http://www.w3.org/2000/svg">
        <rect x="4" y="6" width="16" height="12" rx="2" fill="${color}" stroke="#fff" stroke-width="1.4"/>
        <path fill="#fff" d="M7 10h3v2H7zm7 0h3v2h-3zM7 14h10v1.5H7z"/>
      </svg>
      ${tag}
    </div>`,
    iconSize: [32, 32],
    iconAnchor: [16, 16],
    popupAnchor: [0, -14],
  });
}

function routeLatLngs(route: DriverRoute): [number, number][] {
  if (route.path && route.path.length >= 2) {
    return route.path.map((p) => [p.lat, p.lng]);
  }
  return route.stops.map((s) => [s.lat, s.lng]);
}

function dist2(a: [number, number], b: [number, number]) {
  const dlat = a[0] - b[0];
  const dlng = a[1] - b[1];
  return dlat * dlat + dlng * dlng;
}

/** نزدیک‌ترین نقطه روی مسیر جاده به یک توقف (برای نقاط خارج از خیابان ماشین‌رو) */
function nearestOnPath(
  stop: [number, number],
  path: [number, number][],
): [number, number] {
  let best = path[0]!;
  let bestD = Infinity;
  for (const p of path) {
    const d = dist2(stop, p);
    if (d < bestD) {
      bestD = d;
      best = p;
    }
  }
  return best;
}

function ClickHandler({
  allowAdd,
  onMapClick,
}: {
  allowAdd: boolean;
  onMapClick: (ll: LatLng) => void;
}) {
  useMapEvents({
    click(e) {
      if (!allowAdd) return;
      onMapClick({ lat: e.latlng.lat, lng: e.latlng.lng });
    },
  });
  return null;
}

function FitRoutes({ routes }: { routes: DriverRoute[] }) {
  const map = useMap();
  const fitKey = routes.map((r) => r.driver_id).join("|");
  useEffect(() => {
    const pts: [number, number][] = [];
    for (const r of routes) pts.push(...routeLatLngs(r));
    if (pts.length >= 2) {
      map.fitBounds(L.latLngBounds(pts), {
        padding: [50, 50],
        maxZoom: routes.length === 1 ? 13 : 11,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- فقط fitKey
  }, [fitKey, map]);
  return null;
}

interface Props {
  mode: Mode;
  drivers: Point[];
  passengers: Point[];
  destination: LatLng | null;
  /** برچسب مارکر مبدأ/مقصد روی نقشه */
  depotLabel?: string;
  routes: DriverRoute[];
  /** ایستگاه‌های اتوبوس (اختیاری) */
  stations?: BusStation[];
  /** همه مسیرها برای رنگ‌بندی پایدار (حتی در حالت فوکوس) */
  allRoutes?: DriverRoute[];
  selectedRouteKey?: string | null;
  selectedPassengerId?: string | null;
  /** انتخاب برای حذف قبل از Optimize */
  editTargetId?: string | null;
  /** برچسب وسیله روی نقشه */
  vehicleLabel?: string;
  onSelectDriver: (routeOrDriverId: string | null) => void;
  onSelectPassenger?: (passengerId: string) => void;
  onMapClick: (ll: LatLng) => void;
  focusMode: boolean;
}

export default function MapView({
  mode,
  drivers,
  passengers,
  destination,
  depotLabel = "مقصد: شهرک صنعتی مورچه‌خورت",
  routes,
  stations = [],
  allRoutes,
  selectedRouteKey,
  selectedPassengerId,
  editTargetId,
  vehicleLabel = "راننده",
  onSelectDriver,
  onSelectPassenger,
  onMapClick,
  focusMode,
}: Props) {
  void mode;
  void selectedRouteKey;

  const center = useMemo<[number, number]>(
    () => [ISFAHAN_CENTER.lat, ISFAHAN_CENTER.lng],
    [],
  );

  const colorSource = allRoutes && allRoutes.length > 0 ? allRoutes : routes;

  const colorByDriver = useMemo(() => {
    const m = new Map<string, string>();
    colorSource.forEach((r, i) => {
      m.set(r.driver_id, ROUTE_COLORS[i % ROUTE_COLORS.length]!);
    });
    return m;
  }, [colorSource]);

  const colorByPassenger = useMemo(() => {
    const m = new Map<string, string>();
    colorSource.forEach((r, i) => {
      const c = ROUTE_COLORS[i % ROUTE_COLORS.length]!;
      for (const pid of r.passenger_ids) m.set(pid, c);
    });
    return m;
  }, [colorSource]);

  const driverByPassenger = useMemo(() => {
    const m = new Map<string, string>();
    for (const r of colorSource) {
      for (const pid of r.passenger_ids) m.set(pid, r.driver_id);
    }
    return m;
  }, [colorSource]);

  const orderByPassenger = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of colorSource) {
      r.passenger_ids.forEach((pid, idx) => m.set(pid, idx + 1));
    }
    return m;
  }, [colorSource]);

  const selectPassenger = (passengerId: string) => {
    if (onSelectPassenger) {
      onSelectPassenger(passengerId);
      return;
    }
    const did = driverByPassenger.get(passengerId);
    if (did) onSelectDriver(did);
  };

  const hasRoutes = routes.length > 0;
  const single = focusMode && routes.length === 1 ? routes[0]! : null;
  const focusColor = single
    ? (colorByDriver.get(single.driver_id) ?? "#db2777")
    : "#db2777";

  return (
    <MapContainer
      center={center}
      zoom={12}
      className="h-full w-full"
      zoomControl
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <ClickHandler allowAdd={!hasRoutes} onMapClick={onMapClick} />

      {hasRoutes && <FitRoutes routes={routes} />}

      {destination && (
        <Marker position={[destination.lat, destination.lng]} icon={destIcon()}>
          <Popup>{depotLabel}</Popup>
        </Marker>
      )}

      {/* حالت فوکوس: یک مسیر */}
      {single && (
        <>
          <Polyline
            positions={routeLatLngs(single)}
            pathOptions={{
              color: "#fff",
              weight: 12,
              opacity: 0.45,
              lineCap: "round",
            }}
            interactive={false}
          />
          <Polyline
            positions={routeLatLngs(single)}
            pathOptions={{
              color: focusColor,
              weight: 6,
              opacity: 1,
              lineCap: "round",
            }}
            interactive={false}
          />
          {/* ترتیب توقف‌ها (خط‌چین) — حتی اگر نقطه داخل پیاده‌راه باشد مشخص می‌ماند */}
          <Polyline
            positions={single.stops.map((s) => [s.lat, s.lng] as [number, number])}
            pathOptions={{
              color: focusColor,
              weight: 2,
              opacity: 0.55,
              dashArray: "4 8",
              lineCap: "round",
            }}
            interactive={false}
          />
          {/* از هر توقف تا نزدیک‌ترین نقطهٔ جاده ماشین‌رو */}
          {single.path_is_road &&
            single.stops.map((stop) => {
              const path = routeLatLngs(single);
              if (path.length < 2) return null;
              const from: [number, number] = [stop.lat, stop.lng];
              const to = nearestOnPath(from, path);
              if (dist2(from, to) < 1e-10) return null;
              return (
                <Polyline
                  key={`access-${stop.kind}-${stop.id ?? "dest"}-${stop.lat}`}
                  positions={[from, to]}
                  pathOptions={{
                    color: focusColor,
                    weight: 2,
                    opacity: 0.9,
                    dashArray: "2 6",
                  }}
                  interactive={false}
                />
              );
            })}
          {single.stops.map((stop, idx) => {
            if (stop.kind === "driver") {
              return (
                <Marker
                  key="focus-driver"
                  position={[stop.lat, stop.lng]}
                  icon={carIcon(focusColor, single.driver_id)}
                  zIndexOffset={2000}
                >
                  <Popup>
                    {vehicleLabel} {single.driver_id}
                    {single.depart_hour != null
                      ? ` · حرکت ساعت ${single.depart_hour}`
                      : ""}
                  </Popup>
                </Marker>
              );
            }
            if (stop.kind === "station") {
              return (
                <Marker
                  key={`focus-station-${stop.id}`}
                  position={[stop.lat, stop.lng]}
                  icon={stationIcon(focusColor, stop.id ?? undefined)}
                  zIndexOffset={2100}
                >
                  <Popup>
                    ایستگاه {stop.id}
                    {` · ${single.passenger_ids.length} مسافر`}
                  </Popup>
                </Marker>
              );
            }
            if (stop.kind === "passenger") {
              const order = single.passenger_ids.indexOf(stop.id ?? "") + 1;
              const pid = stop.id ?? "";
              const highlighted = selectedPassengerId === pid;
              return (
                <Marker
                  key={`focus-p-${stop.id}`}
                  position={[stop.lat, stop.lng]}
                  icon={personIcon(focusColor, order > 0 ? order : idx)}
                  zIndexOffset={highlighted ? 2500 : 2000}
                  bubblingMouseEvents={false}
                  eventHandlers={{
                    click: (e) => {
                      L.DomEvent.stopPropagation(e);
                      if (pid) selectPassenger(pid);
                    },
                  }}
                >
                  <Popup>
                    مسافر {stop.id}
                    {single.depart_hour != null
                      ? ` · ساعت ${single.depart_hour}`
                      : ""}
                    {order > 0 ? ` · توقف ${order}` : ""}
                    {single.path_is_road
                      ? " — اگر داخل پیاده‌راه باشد مسیر ماشین تا نزدیک‌ترین خیابان می‌رود"
                      : ""}
                  </Popup>
                </Marker>
              );
            }
            return (
              <Marker
                key="focus-dest"
                position={[stop.lat, stop.lng]}
                icon={destIcon()}
                zIndexOffset={2000}
              >
                <Popup>
                  {stop.id
                    ? `پایان مسیر · منزل راننده ${stop.id}`
                    : depotLabel}
                </Popup>
              </Marker>
            );
          })}
        </>
      )}

      {/* همه مسیرها */}
      {!focusMode &&
        routes.map((route, i) => {
          const color = ROUTE_COLORS[i % ROUTE_COLORS.length]!;
          return (
            <Polyline
              key={routeKey(route)}
              positions={routeLatLngs(route)}
              bubblingMouseEvents={false}
              pathOptions={{
                color,
                weight: 4,
                opacity: 0.85,
              }}
              eventHandlers={{
                click: (e) => {
                  L.DomEvent.stopPropagation(e);
                  onSelectDriver(routeKey(route));
                },
              }}
            />
          );
        })}

      {!focusMode &&
        passengers.map((p) => {
          const color = hasRoutes
            ? (colorByPassenger.get(p.id) ?? UNASSIGNED)
            : DEFAULT_PASSENGER;
          const order = orderByPassenger.get(p.id);
          const assigned = driverByPassenger.has(p.id);
          const highlighted =
            selectedPassengerId === p.id || editTargetId === p.id;
          const canClick = !hasRoutes || assigned;
          return (
            <Marker
              key={p.id}
              position={[p.lat, p.lng]}
              icon={personIcon(color, order)}
              interactive={canClick}
              bubblingMouseEvents={false}
              zIndexOffset={highlighted ? 1200 : 500}
              eventHandlers={
                canClick
                  ? {
                      click: (e) => {
                        L.DomEvent.stopPropagation(e);
                        selectPassenger(p.id);
                      },
                    }
                  : undefined
              }
            >
              <Tooltip direction="top">
                {pointLabel(p)}
                {p.depart_hour != null ? ` · ساعت ${p.depart_hour}` : ""}
                {order ? ` · توقف ${order}` : ""}
                {!hasRoutes
                  ? " · کلیک برای ویرایش"
                  : assigned
                    ? " · کلیک برای جزئیات"
                    : ""}
              </Tooltip>
              <Popup>
                {pointLabel(p)}
                {p.depart_hour != null ? ` · ساعت ${p.depart_hour}` : ""}
                {assigned
                  ? ` → راننده ${driverByPassenger.get(p.id)}`
                  : ""}
              </Popup>
            </Marker>
          );
        })}

      {!focusMode &&
        drivers.map((d) => {
          const assigned = colorByDriver.has(d.id);
          const color = hasRoutes
            ? (colorByDriver.get(d.id) ?? UNASSIGNED)
            : DEFAULT_DRIVER;
          const idle = hasRoutes && !assigned;
          const highlighted = editTargetId === d.id;
          return (
            <Marker
              key={d.id}
              position={[d.lat, d.lng]}
              icon={carIcon(color, d.id)}
              bubblingMouseEvents={false}
              zIndexOffset={highlighted ? 1400 : idle ? 600 : 800}
              eventHandlers={{
                click: (e) => {
                  L.DomEvent.stopPropagation(e);
                  if (!hasRoutes) {
                    onSelectDriver(d.id);
                    return;
                  }
                  const hit = colorSource.find((r) => r.driver_id === d.id);
                  if (hit) onSelectDriver(routeKey(hit));
                  // خودرو بدون مسافر: مسیر ندارد، فقط انتخاب برای مشاهده
                },
              }}
            >
              <Tooltip direction="top">
                {pointLabel(d)}
                {d.depart_hour != null ? ` · ساعت ${d.depart_hour}` : ""}
                {idle
                  ? " · بدون مسافر (مسیر ندارد)"
                  : !hasRoutes
                    ? " · کلیک برای ویرایش"
                    : ""}
              </Tooltip>
              <Popup>
                {pointLabel(d)}
                {d.depart_hour != null ? ` · ساعت ${d.depart_hour}` : ""}
                {idle ? " — بدون مسافر؛ مسیر محاسبه نشده" : ""}
              </Popup>
            </Marker>
          );
        })}

      {!focusMode &&
        stations.map((s) => {
          const color = s.bus_id
            ? (colorByDriver.get(s.bus_id) ?? STATION_COLOR)
            : STATION_COLOR;
          return (
            <Marker
              key={`station-${s.id}`}
              position={[s.lat, s.lng]}
              icon={stationIcon(color, s.id)}
              zIndexOffset={900}
            >
              <Tooltip direction="top">
                ایستگاه {s.id} · {s.passenger_ids.length} مسافر
                {s.bus_id ? ` · اتوبوس ${s.bus_id}` : ""}
              </Tooltip>
              <Popup>
                ایستگاه {s.id}
                {landmarkLabel(s.landmark_kind)
                  ? ` · ${landmarkLabel(s.landmark_kind)}`
                  : ""}
                <br />
                {s.passenger_ids.length} مسافر
                {s.bus_id ? ` → اتوبوس ${s.bus_id}` : ""}
              </Popup>
            </Marker>
          );
        })}
    </MapContainer>
  );
}
