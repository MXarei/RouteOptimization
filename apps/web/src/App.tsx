import { useCallback, useMemo, useState } from "react";
import { optimizeRoutes } from "./api";
import MapView from "./components/MapView";
import {
  buildIsfahanDemo,
  DEMO_DESTINATION,
  DEMO_DESTINATION_LABEL,
} from "./demo";
import type {
  DriverRoute,
  LatLng,
  Mode,
  OptimizeMetrics,
  Point,
} from "./types";

function uid(prefix: string, n: number) {
  return `${prefix}${n}`;
}

function fmtKm(meters: number) {
  return `${(meters / 1000).toFixed(2)} km`;
}

export default function App() {
  const [mode, setMode] = useState<Mode>("driver");
  const [drivers, setDrivers] = useState<Point[]>([]);
  const [passengers, setPassengers] = useState<Point[]>([]);
  const [destination, setDestination] = useState<LatLng | null>(null);
  const [routes, setRoutes] = useState<DriverRoute[]>([]);
  const [metrics, setMetrics] = useState<OptimizeMetrics | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDriverId, setSelectedDriverId] = useState<string>("");
  const [hint, setHint] = useState<string | null>(null);

  const capacity = drivers.length * 3;
  const slotsLeft = capacity - passengers.length;
  const withinCapacity =
    drivers.length > 0 &&
    passengers.length > 0 &&
    passengers.length <= capacity;
  const canOptimize = withinCapacity && destination !== null && !busy;

  const selectedRoute = useMemo(
    () =>
      selectedDriverId
        ? (routes.find((r) => r.driver_id === selectedDriverId) ?? null)
        : null,
    [routes, selectedDriverId],
  );

  /** فقط داده‌ای که باید روی نقشه باشد */
  const mapDrivers = useMemo(() => {
    if (!selectedRoute) return drivers;
    return drivers.filter((d) => d.id === selectedRoute.driver_id);
  }, [drivers, selectedRoute]);

  const mapPassengers = useMemo(() => {
    if (!selectedRoute) return passengers;
    const ids = new Set(selectedRoute.passenger_ids);
    return passengers.filter((p) => ids.has(p.id));
  }, [passengers, selectedRoute]);

  const mapRoutes = useMemo(() => {
    if (!selectedRoute) return routes;
    return [selectedRoute];
  }, [routes, selectedRoute]);

  const optimizeBlockedReason = useMemo(() => {
    if (busy) return null;
    if (canOptimize) return null;
    if (drivers.length === 0) return "حداقل یک راننده اضافه کنید.";
    if (passengers.length === 0) return "حداقل یک مسافر اضافه کنید.";
    if (!destination) {
      return "مقصد را مشخص کنید: حالت «مقصد» را بزنید و روی نقشه کلیک کنید.";
    }
    if (passengers.length > capacity) {
      const needDrivers = Math.ceil(passengers.length / 3);
      return `ظرفیت پر است: ${passengers.length} مسافر با ${drivers.length} راننده جا نمی‌شود (حداکثر ${capacity}). حداقل ${needDrivers} راننده لازم است یا مسافر کم کنید.`;
    }
    return null;
  }, [
    busy,
    canOptimize,
    drivers.length,
    passengers.length,
    destination,
    capacity,
  ]);

  const onMapClick = useCallback(
    (ll: LatLng) => {
      if (routes.length > 0) return; // بعد از Optimize نقشه فقط برای انتخاب مسیر است
      setError(null);
      setSelectedDriverId("");
      setRoutes([]);
      setMetrics(null);
      if (mode === "driver") {
        setDrivers((prev) => [
          ...prev,
          { id: uid("d", prev.length + 1), lat: ll.lat, lng: ll.lng },
        ]);
      } else if (mode === "passenger") {
        setPassengers((prev) => [
          ...prev,
          { id: uid("p", prev.length + 1), lat: ll.lat, lng: ll.lng },
        ]);
      } else {
        setDestination(ll);
      }
    },
    [mode, routes.length],
  );

  const clearAll = () => {
    setDrivers([]);
    setPassengers([]);
    setDestination(null);
    setRoutes([]);
    setMetrics(null);
    setError(null);
    setSelectedDriverId("");
    setHint(null);
  };

  const loadDemo = () => {
    const demo = buildIsfahanDemo();
    setDrivers(demo.drivers);
    setPassengers(demo.passengers);
    setDestination(demo.destination);
    setRoutes([]);
    setMetrics(null);
    setError(null);
    setSelectedDriverId("");
    setHint(null);
  };

  const runOptimize = async () => {
    if (!destination || !canOptimize) return;
    setBusy(true);
    setError(null);
    setSelectedDriverId("");
    try {
      const res = await optimizeRoutes(drivers, passengers, destination);
      if (res.status !== "ok") {
        setRoutes([]);
        setMetrics(res.metrics);
        setError(res.message ?? "مسئله نشدنی است");
      } else {
        setRoutes(res.routes);
        setMetrics(res.metrics);
        setHint(
          "از لیست پایین یک راننده انتخاب کنید تا فقط مسیر همان نفر دیده شود.",
        );
        // به‌صورت پیش‌فرض راننده اول را انتخاب کن
        if (res.routes[0]) {
          setSelectedDriverId(res.routes[0].driver_id);
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <aside className="panel-scroll z-10 flex w-full shrink-0 flex-col gap-4 overflow-y-auto border-b border-slate-800 bg-ink-950/95 p-4 shadow-xl lg:h-full lg:w-[380px] lg:border-b-0 lg:border-l">
        <header>
          <h1 className="text-xl font-bold tracking-tight text-teal-300">
            تخصیص مسافر و مسیریابی
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Multi-Depot VRP · OR-Tools · ظرفیت ۳
          </p>
        </header>

        {!selectedRoute && (
          <>
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  ["driver", "راننده"],
                  ["passenger", "مسافر"],
                  ["destination", "مقصد"],
                ] as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMode(m)}
                  className={`rounded-lg px-2 py-2 text-sm font-semibold transition ${
                    mode === m
                      ? "bg-teal-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-3 gap-2 text-center">
              <Stat label="راننده" value={drivers.length} />
              <Stat label="مسافر" value={passengers.length} />
              <Stat label="اسلات باقی" value={slotsLeft} warn={slotsLeft !== 0} />
            </div>

            <div className="text-xs text-slate-400">
              ظرفیت:{" "}
              <span
                className={withinCapacity ? "text-teal-400" : "text-amber-400"}
              >
                حداکثر ۳ مسافر / راننده ({passengers.length}/{capacity || 0})
              </span>
              {" · "}
              مقصد:{" "}
              <span className={destination ? "text-teal-400" : "text-amber-400"}>
                {!destination
                  ? "ندارد"
                  : Math.abs(destination.lat - DEMO_DESTINATION.lat) < 1e-4 &&
                      Math.abs(destination.lng - DEMO_DESTINATION.lng) < 1e-4
                    ? DEMO_DESTINATION_LABEL
                    : "تعیین شد"}
              </span>
            </div>

            <button
              type="button"
              disabled={!canOptimize}
              onClick={runOptimize}
              title={optimizeBlockedReason ?? undefined}
              className="rounded-xl bg-teal-600 px-4 py-3 text-sm font-bold text-white transition enabled:hover:bg-teal-500 disabled:cursor-not-allowed disabled:bg-slate-700 disabled:text-slate-400"
            >
              {busy
                ? "در حال حل… صبر کنید (تا ۲ دقیقه)"
                : routes.length > 0
                  ? "Optimize دوباره"
                  : "Optimize — محاسبه مسیرها"}
            </button>

            {optimizeBlockedReason && (
              <p className="rounded-lg border border-amber-700/50 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
                {optimizeBlockedReason}
              </p>
            )}

            {busy && (
              <p className="rounded-lg border border-amber-700/50 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
                در حال بهینه‌سازی…
              </p>
            )}

            <button
              type="button"
              onClick={loadDemo}
              disabled={busy}
              className="rounded-xl border border-teal-800/80 bg-teal-950/40 px-4 py-2 text-sm font-semibold text-teal-200 hover:bg-teal-900/50 disabled:opacity-50"
            >
              دمو اصفهان · ۹۰ راننده / ۲۷۰ مسافر
            </button>

            <button
              type="button"
              onClick={clearAll}
              className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              پاک کردن همه
            </button>
          </>
        )}

        {error && (
          <div className="rounded-lg border border-red-900/60 bg-red-950/50 px-3 py-2 text-sm text-red-300">
            {error}
          </div>
        )}

        {hint && !selectedRoute && (
          <p className="rounded-lg border border-amber-700/50 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
            {hint}
          </p>
        )}

        {/* انتخاب راننده — کنترل اصلی */}
        {routes.length > 0 && (
          <section className="space-y-2 rounded-xl border border-teal-700/50 bg-teal-950/30 p-3">
            <label className="block text-sm font-bold text-teal-200">
              انتخاب راننده
            </label>
            <select
              className="w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-3 text-sm text-white outline-none focus:border-teal-500"
              value={selectedDriverId}
              onChange={(e) => {
                setSelectedDriverId(e.target.value);
                setHint(null);
              }}
            >
              <option value="">— همه مسیرها —</option>
              {routes.map((r) => (
                <option key={r.driver_id} value={r.driver_id}>
                  {r.driver_id} ({r.passenger_ids.join(", ")}) ·{" "}
                  {fmtKm(r.distance_m)}
                </option>
              ))}
            </select>
          </section>
        )}

        {/* جزئیات فقط راننده انتخاب‌شده */}
        {selectedRoute && (
          <section className="space-y-3 rounded-xl border-2 border-pink-400 bg-pink-950/50 p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-bold text-pink-200">
                فقط این راننده
              </h2>
              <button
                type="button"
                className="rounded-md bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                onClick={() => setSelectedDriverId("")}
              >
                نمایش همه
              </button>
            </div>

            <div className="rounded-lg bg-black/40 px-3 py-3">
              <div className="text-[11px] text-slate-400">نام راننده</div>
              <div className="text-2xl font-bold text-teal-300">
                {selectedRoute.driver_id}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                مسافت: {fmtKm(selectedRoute.distance_m)}
              </div>
            </div>

            <div>
              <div className="mb-2 text-sm font-bold text-pink-200">
                مسافرهای این راننده
              </div>
              <ul className="space-y-2">
                {selectedRoute.passenger_ids.map((pid, i) => (
                  <li
                    key={pid}
                    className="flex items-center gap-3 rounded-lg bg-black/30 px-3 py-3 text-base text-white"
                  >
                    <span className="flex h-8 w-8 items-center justify-center rounded-full bg-pink-500 text-sm font-bold">
                      {i + 1}
                    </span>
                    <span className="font-bold">{pid}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-lg bg-red-950/50 px-3 py-2 text-sm text-red-200">
              مقصد: شهرک صنعتی مورچه‌خورت
            </div>
          </section>
        )}

        {metrics && !selectedRoute && (
          <section className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
            <h2 className="text-sm font-bold text-slate-200">متریک‌ها</h2>
            <MetricRow
              label="مجموع مسافت"
              value={fmtKm(metrics.total_distance_m)}
            />
            <MetricRow
              label="میانگین مسیر"
              value={fmtKm(metrics.mean_distance_m)}
            />
            <MetricRow
              label="بیشینه مسیر"
              value={fmtKm(metrics.max_distance_m)}
            />
            <MetricRow
              label="زمان حل"
              value={`${metrics.solve_time_sec.toFixed(2)} s`}
            />
            <MetricRow
              label="هندسه مسیر"
              value={
                metrics.road_geometry
                  ? "جاده واقعی (OSRM)"
                  : "خط مستقیم (fallback)"
              }
            />
          </section>
        )}
      </aside>

      <main className="relative min-h-[50vh] flex-1 lg:min-h-0">
        <MapView
          mode={mode}
          drivers={mapDrivers}
          passengers={mapPassengers}
          destination={destination}
          routes={mapRoutes}
          selectedDriverId={selectedDriverId || null}
          onSelectDriver={(id) => {
            setSelectedDriverId(id ?? "");
            setHint(null);
          }}
          onMapClick={onMapClick}
          focusMode={Boolean(selectedRoute)}
        />
      </main>
    </div>
  );
}

function Stat({
  label,
  value,
  warn,
}: {
  label: string;
  value: number;
  warn?: boolean;
}) {
  return (
    <div className="rounded-lg bg-slate-900 px-2 py-3">
      <div
        className={`text-lg font-bold ${warn ? "text-amber-400" : "text-white"}`}
      >
        {value}
      </div>
      <div className="text-[11px] text-slate-400">{label}</div>
    </div>
  );
}

function MetricRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2 text-xs">
      <span className="text-slate-400">{label}</span>
      <span className="font-medium text-slate-200">{value}</span>
    </div>
  );
}
