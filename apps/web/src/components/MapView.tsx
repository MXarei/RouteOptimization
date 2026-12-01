import { useEffect, useMemo } from "react";
import {
  CircleMarker,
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
import type { DriverRoute, LatLng, Mode, Point } from "../types";
import { ISFAHAN_CENTER, ROUTE_COLORS } from "../types";

function orderIcon(n: number, kind: "driver" | "passenger" | "dest") {
  const bg =
    kind === "driver" ? "#0d9488" : kind === "dest" ? "#ef4444" : "#db2777";
  const label = kind === "dest" ? "م" : kind === "driver" ? "ر" : String(n);
  return L.divIcon({
    className: "route-order-icon",
    html: `<div style="
      min-width:28px;height:28px;padding:0 7px;border-radius:999px;
      background:${bg};color:#fff;font-weight:700;font-size:13px;
      display:flex;align-items:center;justify-content:center;
      border:2px solid #fff;box-shadow:0 2px 10px rgba(0,0,0,.45);
      font-family:Vazirmatn,Tahoma,sans-serif;
    ">${label}</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

function destIcon() {
  return L.divIcon({
    className: "",
    html: `<div style="width:22px;height:22px;border-radius:999px;background:#ef4444;border:3px solid #fff;box-shadow:0 1px 6px rgba(0,0,0,.5)"></div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
}

function routeLatLngs(route: DriverRoute): [number, number][] {
  if (route.path && route.path.length >= 2) {
    return route.path.map((p) => [p.lat, p.lng]);
  }
  return route.stops.map((s) => [s.lat, s.lng]);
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
  useEffect(() => {
    const pts: [number, number][] = [];
    for (const r of routes) pts.push(...routeLatLngs(r));
    if (pts.length >= 2) {
      map.fitBounds(L.latLngBounds(pts), {
        padding: [50, 50],
        maxZoom: routes.length === 1 ? 13 : 11,
      });
    }
  }, [routes, map]);
  return null;
}

function FitPoints({
  drivers,
  passengers,
  destination,
}: {
  drivers: Point[];
  passengers: Point[];
  destination: LatLng | null;
}) {
  const map = useMap();
  useEffect(() => {
    const pts: [number, number][] = [];
    for (const d of drivers) pts.push([d.lat, d.lng]);
    for (const p of passengers) pts.push([p.lat, p.lng]);
    if (destination) pts.push([destination.lat, destination.lng]);
    if (pts.length >= 2) {
      map.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 12 });
    }
  }, [drivers, passengers, destination, map]);
  return null;
}

interface Props {
  mode: Mode;
  drivers: Point[];
  passengers: Point[];
  destination: LatLng | null;
  routes: DriverRoute[];
  selectedDriverId: string | null;
  onSelectDriver: (driverId: string | null) => void;
  onMapClick: (ll: LatLng) => void;
  /** وقتی true است فقط همان یک مسیر (از قبل فیلترشده) رسم می‌شود */
  focusMode: boolean;
}

export default function MapView({
  mode,
  drivers,
  passengers,
  destination,
  routes,
  selectedDriverId,
  onSelectDriver,
  onMapClick,
  focusMode,
}: Props) {
  void mode;
  void selectedDriverId;

  const center = useMemo<[number, number]>(
    () => [ISFAHAN_CENTER.lat, ISFAHAN_CENTER.lng],
    [],
  );

  const hasRoutes = routes.length > 0;
  const single = focusMode && routes.length === 1 ? routes[0]! : null;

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

      {hasRoutes ? (
        <FitRoutes routes={routes} />
      ) : (
        <FitPoints
          drivers={drivers}
          passengers={passengers}
          destination={destination}
        />
      )}

      {destination && (
        <Marker position={[destination.lat, destination.lng]} icon={destIcon()}>
          <Popup>مقصد: شهرک صنعتی مورچه‌خورت</Popup>
        </Marker>
      )}

      {/* حالت فوکوس: فقط یک مسیر جاده‌ای + برچسب توقف‌ها */}
      {single && (
        <>
          <Polyline
            positions={routeLatLngs(single)}
            pathOptions={{
              color: "#fce7f3",
              weight: 14,
              opacity: 0.5,
              lineCap: "round",
            }}
            interactive={false}
          />
          <Polyline
            positions={routeLatLngs(single)}
            pathOptions={{
              color: "#db2777",
              weight: 6,
              opacity: 1,
              lineCap: "round",
            }}
            interactive={false}
          />
          {single.stops.map((stop, idx) => {
            if (stop.kind === "driver") {
              return (
                <Marker
                  key="focus-driver"
                  position={[stop.lat, stop.lng]}
                  icon={orderIcon(0, "driver")}
                  zIndexOffset={2000}
                >
                  <Popup>راننده {single.driver_id}</Popup>
                </Marker>
              );
            }
            if (stop.kind === "passenger") {
              const order = single.passenger_ids.indexOf(stop.id ?? "") + 1;
              return (
                <Marker
                  key={`focus-p-${stop.id}`}
                  position={[stop.lat, stop.lng]}
                  icon={orderIcon(order > 0 ? order : idx, "passenger")}
                  zIndexOffset={2000}
                >
                  <Popup>
                    توقف {order}: {stop.id}
                  </Popup>
                </Marker>
              );
            }
            return (
              <Marker
                key="focus-dest"
                position={[stop.lat, stop.lng]}
                icon={orderIcon(0, "dest")}
                zIndexOffset={2000}
              >
                <Popup>مقصد: مورچه‌خورت</Popup>
              </Marker>
            );
          })}
        </>
      )}

      {/* حالت همه مسیرها */}
      {!focusMode &&
        routes.map((route, i) => (
          <Polyline
            key={route.driver_id}
            positions={routeLatLngs(route)}
            bubblingMouseEvents={false}
            pathOptions={{
              color: ROUTE_COLORS[i % ROUTE_COLORS.length],
              weight: 4,
              opacity: 0.8,
            }}
            eventHandlers={{
              click: (e) => {
                L.DomEvent.stopPropagation(e);
                onSelectDriver(route.driver_id);
              },
            }}
          />
        ))}

      {!focusMode &&
        passengers.map((p) => (
          <CircleMarker
            key={p.id}
            center={[p.lat, p.lng]}
            radius={3}
            interactive={false}
            pathOptions={{
              color: "#fff",
              weight: 1,
              fillColor: "#f59e0b",
              fillOpacity: 0.85,
            }}
          />
        ))}

      {!focusMode &&
        drivers.map((d) => (
          <CircleMarker
            key={d.id}
            center={[d.lat, d.lng]}
            radius={9}
            bubblingMouseEvents={false}
            pathOptions={{
              color: "#fff",
              weight: 2,
              fillColor: "#0d9488",
              fillOpacity: 1,
            }}
            eventHandlers={{
              click: (e) => {
                L.DomEvent.stopPropagation(e);
                onSelectDriver(d.id);
              },
            }}
          >
            <Tooltip direction="top">{`راننده ${d.id}`}</Tooltip>
          </CircleMarker>
        ))}
    </MapContainer>
  );
}
