import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  clearBusScenarioOnApi,
  clearScenarioOnApi,
  fetchHealth,
  fetchRouteGeometry,
  loadBusScenarioFromApi,
  loadScenarioFromApi,
  optimizeBusRoutes,
  optimizeRoutes,
  saveBusScenarioToApi,
  saveScenarioToApi,
} from "./api";
import MapView from "./components/MapView";
import {
  buildBusIsfahanDemo,
  buildIsfahanDemo,
  DEMO_DESTINATION,
  DEMO_DESTINATION_LABEL,
} from "./demo";
import {
  clearLocalBusScenario,
  loadLocalBusScenario,
  saveLocalBusScenario,
  saveLocalScenario,
  slimBusScenarioForStorage,
  slimScenarioForStorage,
} from "./storage";
import type {
  BusOptimizeMetrics,
  BusStation,
  DepartHour,
  DriverRoute,
  FleetMode,
  LatLng,
  Mode,
  OptimizeMetrics,
  Point,
  QualityMode,
  TripDirection,
  TripLegs,
} from "./types";
import {
  BUS_CAPACITY,
  QUALITY_OPTIONS,
  TRIP_LEGS_OPTIONS,
  needsDepartHour,
  participatesIn,
  pointLabel,
  routeKey,
  tripLegsLabel,
} from "./types";

/** شناسه یکتا بر اساس بزرگ‌ترین شمارهٔ موجود (نه length — بعد از حذف تکراری می‌ساخت) */
function nextId(prefix: "d" | "p" | "b", points: Point[]): string {
  let max = 0;
  for (const p of points) {
    if (!p.id.startsWith(prefix)) continue;
    const n = Number(p.id.slice(prefix.length));
    if (Number.isFinite(n) && n > max) max = n;
  }
  return `${prefix}${max + 1}`;
}

function dedupeById(points: Point[]): { points: Point[]; removed: number } {
  const seen = new Set<string>();
  const out: Point[] = [];
  let removed = 0;
  for (const p of points) {
    if (seen.has(p.id)) {
      removed += 1;
      continue;
    }
    seen.add(p.id);
    out.push(p);
  }
  return { points: out, removed };
}

/** ادغام دو لیست بر اساس id — فیلدهای پرتر اولویت دارند */
function mergePointsById(a: Point[], b: Point[]): Point[] {
  const map = new Map<string, Point>();
  for (const p of [...a, ...b]) {
    const prev = map.get(p.id);
    if (!prev) {
      map.set(p.id, { ...p });
      continue;
    }
    map.set(p.id, {
      ...prev,
      ...p,
      name: (p.name && p.name.trim()) || prev.name || null,
      trip_legs: p.trip_legs ?? prev.trip_legs ?? "both",
      depart_hour:
        p.depart_hour === 16 || p.depart_hour === 18
          ? p.depart_hour
          : prev.depart_hour === 16 || prev.depart_hour === 18
            ? prev.depart_hour
            : null,
      lat: p.lat ?? prev.lat,
      lng: p.lng ?? prev.lng,
    });
  }
  return [...map.values()];
}

/** برای برگشت: اگر ساعت نداشت، ساعت پیش‌فرض بگذار */
function ensureReturnHours(
  points: Point[],
  defaultHour: DepartHour,
): Point[] {
  return points.map((p) => {
    if (!needsDepartHour(p.trip_legs)) return p;
    if (p.depart_hour === 16 || p.depart_hour === 18) return p;
    return { ...p, depart_hour: defaultHour };
  });
}

function fmtKm(meters: number) {
  return `${(meters / 1000).toFixed(2)} km`;
}

function matchesSearch(p: Point, q: string): boolean {
  if (!q) return true;
  const s = q.trim().toLowerCase();
  return (
    p.id.toLowerCase().includes(s) ||
    (p.name ?? "").toLowerCase().includes(s)
  );
}

/** اگر اضافه کردن یک مسافر با این مشخصات ظرفیت را رد کند، پیام خطا؛ وگرنه null */
function passengerCapacityBlockReason(
  drivers: Point[],
  passengers: Point[],
  legs: TripLegs,
  hour: DepartHour,
): string | null {
  if (legs === "to_work" || legs === "both") {
    const nd = drivers.filter((d) =>
      participatesIn(d.trip_legs, "to_work"),
    ).length;
    const np = passengers.filter((p) =>
      participatesIn(p.trip_legs, "to_work"),
    ).length;
    if (nd === 0) {
      return "برای مسیر رفت هنوز خودرویی نیست؛ اول راننده اضافه کنید.";
    }
    if (np >= nd * 3) {
      return "ظرفیت تکمیل است — حداکثر ۳ مسافر برای هر خودرو در مسیر رفت.";
    }
  }
  if (legs === "to_home" || legs === "both") {
    const nd = drivers.filter(
      (d) =>
        participatesIn(d.trip_legs, "to_home") && d.depart_hour === hour,
    ).length;
    const np = passengers.filter(
      (p) =>
        participatesIn(p.trip_legs, "to_home") && p.depart_hour === hour,
    ).length;
    if (nd === 0) {
      return `برای برگشت ساعت ${hour} خودرویی نیست؛ اول راننده با همین ساعت اضافه کنید.`;
    }
    if (np >= nd * 3) {
      return `ظرفیت تکمیل است — ساعت ${hour}، حداکثر ۳ مسافر برای هر خودرو.`;
    }
  }
  return null;
}

export default function App() {
  const [fleet, setFleet] = useState<FleetMode>("taxi");
  const [mode, setMode] = useState<Mode>("driver");
  const [drivers, setDrivers] = useState<Point[]>([]);
  const [passengers, setPassengers] = useState<Point[]>([]);
  const [destination, setDestination] = useState<LatLng | null>(null);
  /** مسیرهای رفت و برگشت کاملاً جدا ذخیره/نمایش می‌شوند */
  const [routesWork, setRoutesWork] = useState<DriverRoute[]>([]);
  const [routesHome, setRoutesHome] = useState<DriverRoute[]>([]);
  const [metricsWork, setMetricsWork] = useState<OptimizeMetrics | null>(null);
  const [metricsHome, setMetricsHome] = useState<OptimizeMetrics | null>(null);
  /** ناوگان اتوبوس — کاملاً جدا از تاکسی */
  const [buses, setBuses] = useState<Point[]>([]);
  const [busPassengers, setBusPassengers] = useState<Point[]>([]);
  const [busDestination, setBusDestination] = useState<LatLng | null>(null);
  const [busRoutes, setBusRoutes] = useState<DriverRoute[]>([]);
  const [busStations, setBusStations] = useState<BusStation[]>([]);
  const [busMetrics, setBusMetrics] = useState<BusOptimizeMetrics | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedRouteKey, setSelectedRouteKey] = useState<string>("");
  const [selectedPassengerId, setSelectedPassengerId] = useState<string>("");
  /** انتخاب برای حذف/ویرایش قبل از Optimize */
  const [editTarget, setEditTarget] = useState<{
    kind: "driver" | "passenger";
    id: string;
  } | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [geomLoading, setGeomLoading] = useState(false);
  const [saveStatus, setSaveStatus] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [quality, setQuality] = useState<QualityMode>("balanced");
  const [direction, setDirection] = useState<TripDirection>("to_work");
  /** پیش‌فرض ثبت بعدی = جهت فعلی پنل */
  const [draftLegs, setDraftLegs] = useState<TripLegs>("to_work");
  const [draftName, setDraftName] = useState("");
  const [departHour, setDepartHour] = useState<DepartHour>(16);
  const [searchQuery, setSearchQuery] = useState("");
  const [dbOnline, setDbOnline] = useState<boolean | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const saveTimer = useRef<number | null>(null);
  const skipNextAutosave = useRef(false);
  const busSaveTimer = useRef<number | null>(null);

  const isBus = fleet === "bus";

  const activeDrivers = useMemo(
    () => drivers.filter((d) => participatesIn(d.trip_legs, direction)),
    [drivers, direction],
  );
  const activePassengers = useMemo(
    () => passengers.filter((p) => participatesIn(p.trip_legs, direction)),
    [passengers, direction],
  );

  const capacity = isBus
    ? buses.length * BUS_CAPACITY
    : activeDrivers.length * 3;
  const pax16 = activePassengers.filter((p) => p.depart_hour === 16).length;
  const pax18 = activePassengers.filter((p) => p.depart_hour === 18).length;
  const drv16 = activeDrivers.filter((d) => d.depart_hour === 16).length;
  const drv18 = activeDrivers.filter((d) => d.depart_hour === 18).length;
  const cap16 = drv16 * 3;
  const cap18 = drv18 * 3;
  const slotsLeft = isBus
    ? capacity - busPassengers.length
    : direction === "to_home"
      ? cap16 - pax16 + (cap18 - pax18)
      : capacity - activePassengers.length;
  const withinCapacity = isBus
    ? buses.length > 0 &&
      busPassengers.length > 0 &&
      busPassengers.length <= capacity
    : activeDrivers.length > 0 &&
      activePassengers.length > 0 &&
      (direction === "to_home"
        ? (pax16 === 0 || (drv16 > 0 && pax16 <= cap16)) &&
          (pax18 === 0 || (drv18 > 0 && pax18 <= cap18))
        : activePassengers.length <= capacity);
  const homeHoursOk =
    isBus ||
    direction === "to_work" ||
    (activePassengers.length > 0 &&
      activeDrivers.length > 0 &&
      activePassengers.every(
        (p) => p.depart_hour === 16 || p.depart_hour === 18,
      ) &&
      activeDrivers.every(
        (d) => d.depart_hour === 16 || d.depart_hour === 18,
      ));
  const activeDestination = isBus ? busDestination : destination;
  const routes = direction === "to_home" ? routesHome : routesWork;
  const metrics = direction === "to_home" ? metricsHome : metricsWork;
  const setRoutes = direction === "to_home" ? setRoutesHome : setRoutesWork;
  const setMetrics = direction === "to_home" ? setMetricsHome : setMetricsWork;
  const activeRoutes = isBus ? busRoutes : routes;
  const canOptimize =
    withinCapacity && activeDestination !== null && !busy && homeHoursOk;

  const filteredDrivers = useMemo(
    () =>
      (isBus ? buses : drivers).filter((d) => matchesSearch(d, searchQuery)),
    [isBus, buses, drivers, searchQuery],
  );
  const filteredPassengers = useMemo(
    () =>
      (isBus ? busPassengers : passengers).filter((p) =>
        matchesSearch(p, searchQuery),
      ),
    [isBus, busPassengers, passengers, searchQuery],
  );

  const editingPoint = useMemo(() => {
    if (!editTarget) return null;
    const vehicles = isBus ? buses : drivers;
    const pax = isBus ? busPassengers : passengers;
    const list = editTarget.kind === "driver" ? vehicles : pax;
    return list.find((p) => p.id === editTarget.id) ?? null;
  }, [editTarget, isBus, buses, drivers, busPassengers, passengers]);

  const selectedRoute = useMemo(
    () =>
      selectedRouteKey
        ? (activeRoutes.find((r) => routeKey(r) === selectedRouteKey) ?? null)
        : null,
    [activeRoutes, selectedRouteKey],
  );

  /** فقط داده‌ای که باید روی نقشه باشد */
  const mapDrivers = useMemo(() => {
    const all = isBus ? buses : drivers;
    if (!selectedRoute) return all;
    return all.filter((d) => d.id === selectedRoute.driver_id);
  }, [isBus, buses, drivers, selectedRoute]);

  const mapPassengers = useMemo(() => {
    const all = isBus ? busPassengers : passengers;
    if (!selectedRoute) return all;
    const ids = new Set(selectedRoute.passenger_ids);
    return all.filter((p) => ids.has(p.id));
  }, [isBus, busPassengers, passengers, selectedRoute]);

  const mapRoutes = useMemo(() => {
    if (!selectedRoute) return activeRoutes;
    return [selectedRoute];
  }, [activeRoutes, selectedRoute]);

  const mapStations = useMemo(() => {
    if (!isBus) return [];
    if (!selectedRoute) return busStations;
    return busStations.filter((s) => s.bus_id === selectedRoute.driver_id);
  }, [isBus, busStations, selectedRoute]);

  // بارگذاری اولیه: ادغام راننده/مسافر از «رفت» و «برگشت» + سناریوی اتوبوس
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const health = await fetchHealth();
      if (!cancelled) setDbOnline(health?.database ?? false);

      const work = await loadScenarioFromApi("to_work");
      const home = await loadScenarioFromApi("to_home");
      if (cancelled) return;

      const mergedDrivers = dedupeById(
        mergePointsById(work?.drivers ?? [], home?.drivers ?? []),
      ).points;
      const mergedPassengers = dedupeById(
        mergePointsById(work?.passengers ?? [], home?.passengers ?? []),
      ).points;
      const dest =
        work?.destination ?? home?.destination ?? null;
      const workRoutes = work?.routes ?? [];
      const homeRoutes = (home?.routes ?? []).map((r) =>
        r.depart_hour === 16 || r.depart_hour === 18
          ? r
          : { ...r, depart_hour: r.depart_hour ?? null },
      );

      skipNextAutosave.current = true;
      setDrivers(mergedDrivers);
      setPassengers(mergedPassengers);
      setDestination(dest);
      setRoutesWork(workRoutes);
      setRoutesHome(homeRoutes);
      setMetricsWork(work?.metrics ?? null);
      setMetricsHome(home?.metrics ?? null);
      setDirection("to_work");
      if (workRoutes[0]) setSelectedRouteKey(routeKey(workRoutes[0]));
      else setSelectedRouteKey("");

      const fromDb = health?.database === true;
      if (mergedDrivers.length > 0 || mergedPassengers.length > 0) {
        setHint(
          fromDb
            ? `بارگذاری جدا: رفت ${workRoutes.length} مسیر · برگشت ${homeRoutes.length} مسیر · ${mergedDrivers.length} خودرو.`
            : "داده‌ها از فایل پشتیبان خوانده شد.",
        );
        setSaveStatus(
          fromDb
            ? `رفت: ${workRoutes.length} مسیر · برگشت: ${homeRoutes.length} مسیر`
            : "از فایل — دیتابیس قطع است",
        );
      } else {
        setHint(
          fromDb
            ? "دیتابیس خالی است — با انتخاب روی نقشه ذخیرهٔ خودکار می‌شود."
            : "دیتابیس در دسترس نیست.",
        );
      }

      const busRemote = await loadBusScenarioFromApi();
      const busLocal = loadLocalBusScenario();
      const busSrc =
        busRemote &&
        (busRemote.buses.length > 0 ||
          busRemote.passengers.length > 0 ||
          busRemote.routes.length > 0 ||
          busRemote.destination)
          ? busRemote
          : busLocal;
      if (busSrc && !cancelled) {
        const bFix = dedupeById(busSrc.buses);
        const pFix = dedupeById(busSrc.passengers);
        setBuses(bFix.points);
        setBusPassengers(pFix.points);
        setBusDestination(busSrc.destination);
        if (bFix.removed + pFix.removed > 0) {
          setBusRoutes([]);
          setBusStations([]);
          setBusMetrics(null);
        } else {
          setBusRoutes(busSrc.routes);
          setBusStations(busSrc.stations);
          setBusMetrics(busSrc.metrics);
        }
      }
      setHydrated(true);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** ذخیرهٔ فقط همان جهت — مسیر رفت و برگشت مخلوط نمی‌شوند */
  const persistNow = useCallback(async () => {
    const title = direction === "to_home" ? "برگشت" : "رفت";
    const dirRoutes = direction === "to_home" ? routesHome : routesWork;
    const dirMetrics = direction === "to_home" ? metricsHome : metricsWork;
    // برگشت: فقط مسیرهایی که ساعت دارند
    const routesToSave =
      direction === "to_home"
        ? dirRoutes.filter(
            (r) => r.depart_hour === 16 || r.depart_hour === 18,
          )
        : dirRoutes.map((r) => ({ ...r, depart_hour: null }));
    const payload = slimScenarioForStorage({
      drivers,
      passengers,
      destination:
        direction === "to_home"
          ? destination ?? DEMO_DESTINATION
          : destination,
      routes: routesToSave,
      metrics: dirMetrics,
      direction,
    });
    setSaving(true);
    const remote = await saveScenarioToApi(payload);
    setSaving(false);
    if (remote.ok) {
      saveLocalScenario(payload);
      setSaveStatus(
        `ذخیره «${title}» ✓ · ${routesToSave.length} مسیر` +
          (direction === "to_home"
            ? ` (ساعت‌دار)`
            : ""),
      );
      return true;
    }
    setSaveStatus(`ذخیره «${title}» نشد: ${remote.detail ?? "سرور قطع"}`);
    return false;
  }, [
    drivers,
    passengers,
    destination,
    routesWork,
    routesHome,
    metricsWork,
    metricsHome,
    direction,
  ]);

  // با هر تغییر نقاط/مسیر — بعد از hydrate — خودکار ذخیره کن
  useEffect(() => {
    if (!hydrated) return;
    if (skipNextAutosave.current) {
      skipNextAutosave.current = false;
      return;
    }
    if (saveTimer.current) window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => {
      void persistNow();
    }, 700);
    return () => {
      if (saveTimer.current) window.clearTimeout(saveTimer.current);
    };
  }, [
    hydrated,
    persistNow,
    drivers,
    passengers,
    destination,
    routesWork,
    routesHome,
    metricsWork,
    metricsHome,
    direction,
  ]);

  /** ذخیرهٔ خودکار سناریوی اتوبوس در DB (+ پشتیبان محلی) */
  const persistBusNow = useCallback(async () => {
    const payload = slimBusScenarioForStorage({
      buses,
      passengers: busPassengers,
      destination: busDestination,
      routes: busRoutes,
      stations: busStations,
      metrics: busMetrics,
    });
    setSaving(true);
    const remote = await saveBusScenarioToApi(payload);
    setSaving(false);
    saveLocalBusScenario(payload);
    if (remote.ok) {
      setSaveStatus("ذخیره خودکار «اتوبوس» ✓");
      return true;
    }
    setSaveStatus(`ذخیره «اتوبوس» نشد: ${remote.detail ?? "سرور قطع"}`);
    return false;
  }, [buses, busPassengers, busDestination, busRoutes, busStations, busMetrics]);

  useEffect(() => {
    if (!hydrated || !isBus) return;
    if (busSaveTimer.current) window.clearTimeout(busSaveTimer.current);
    busSaveTimer.current = window.setTimeout(() => {
      void persistBusNow();
    }, 700);
    return () => {
      if (busSaveTimer.current) window.clearTimeout(busSaveTimer.current);
    };
  }, [
    hydrated,
    isBus,
    persistBusNow,
    buses,
    busPassengers,
    busDestination,
    busRoutes,
    busStations,
    busMetrics,
  ]);

  // اگر مسیرها هنوز خط مستقیم‌اند (مثلاً دادهٔ ذخیره‌شدهٔ قدیمی)، همه را جاده‌ای کن
  const needsRoadGeomKey = useMemo(
    () =>
      activeRoutes
        .filter((r) => !r.path_is_road && r.stops.length >= 2)
        .map((r) => routeKey(r))
        .join("|"),
    [activeRoutes],
  );

  useEffect(() => {
    if (!needsRoadGeomKey) return;
    const pendingIds = new Set(needsRoadGeomKey.split("|").filter(Boolean));
    const pending = activeRoutes.filter((r) => pendingIds.has(routeKey(r)));
    if (pending.length === 0) return;

    let cancelled = false;
    setGeomLoading(true);
    Promise.all(
      pending.map(async (r) => {
        const geo = await fetchRouteGeometry(
          r.stops.map((s) => ({ lat: s.lat, lng: s.lng })),
        );
        return { key: routeKey(r), geo };
      }),
    )
      .then((results) => {
        if (cancelled) return;
        const apply = (prev: DriverRoute[]) =>
          prev.map((r) => {
            const hit = results.find((x) => x.key === routeKey(r));
            if (!hit || r.path_is_road) return r;
            return {
              ...r,
              path: hit.geo.path,
              path_is_road: hit.geo.path_is_road,
            };
          });
        if (isBus) {
          setBusRoutes(apply);
          if (results.some((x) => x.geo.path_is_road)) {
            setBusMetrics((m) => (m ? { ...m, road_geometry: true } : m));
          }
        } else {
          setRoutes(apply);
          if (results.some((x) => x.geo.path_is_road)) {
            setMetrics((m) => (m ? { ...m, road_geometry: true } : m));
          }
        }
      })
      .finally(() => {
        if (!cancelled) setGeomLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // فقط وقتی مجموعه‌ی مسیرهای بدون هندسه عوض شود
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [needsRoadGeomKey]);

  const optimizeBlockedReason = useMemo(() => {
    if (busy) return null;
    if (canOptimize) return null;
    if (isBus) {
      if (buses.length === 0) return "حداقل یک اتوبوس اضافه کنید.";
      if (busPassengers.length === 0) return "حداقل یک مسافر اتوبوس اضافه کنید.";
      if (!busDestination) {
        return "مقصد را مشخص کنید: حالت «مقصد» را بزنید و روی نقشه کلیک کنید.";
      }
      if (busPassengers.length > capacity) {
        const need = Math.ceil(busPassengers.length / BUS_CAPACITY);
        return `${busPassengers.length} مسافر با ${buses.length} اتوبوس جا نمی‌شود (ظرفیت ${BUS_CAPACITY}). حداقل ${need} اتوبوس لازم است.`;
      }
      return null;
    }
    if (activeDrivers.length === 0) {
      return drivers.length === 0
        ? "حداقل یک راننده اضافه کنید."
        : "هیچ راننده‌ای برای این جهت (رفت/برگشت) فعال نیست.";
    }
    if (activePassengers.length === 0) {
      return passengers.length === 0
        ? "حداقل یک مسافر اضافه کنید."
        : "هیچ مسافری برای این جهت (رفت/برگشت) فعال نیست.";
    }
    if (!destination) {
      return direction === "to_home"
        ? "مبدأ مورچه‌خورت تنظیم نشده."
        : "مقصد را مشخص کنید: حالت «مقصد» را بزنید و روی نقشه کلیک کنید.";
    }
    if (direction === "to_home" && !homeHoursOk) {
      return "برای مسیر برگشت، ساعت حرکت هر راننده و مسافر فعال باید ۱۶ یا ۱۸ باشد.";
    }
    if (direction === "to_home" && pax16 > 0 && drv16 === 0) {
      return `ساعت ۱۶: ${pax16} مسافر هست ولی راننده‌ای برای این ساعت ثبت نشده.`;
    }
    if (direction === "to_home" && pax18 > 0 && drv18 === 0) {
      return `ساعت ۱۸: ${pax18} مسافر هست ولی راننده‌ای برای این ساعت ثبت نشده.`;
    }
    if (direction === "to_home" && pax16 > cap16) {
      return `ساعت ۱۶: ${pax16} مسافر با ${drv16} راننده جا نمی‌شود (ظرفیت ${cap16}).`;
    }
    if (direction === "to_home" && pax18 > cap18) {
      return `ساعت ۱۸: ${pax18} مسافر با ${drv18} راننده جا نمی‌شود (ظرفیت ${cap18}).`;
    }
    if (direction === "to_work" && activePassengers.length > capacity) {
      const needDrivers = Math.ceil(activePassengers.length / 3);
      return `ظرفیت پر است: ${activePassengers.length} مسافر فعال با ${activeDrivers.length} راننده جا نمی‌شود (حداکثر ${capacity}). حداقل ${needDrivers} راننده لازم است.`;
    }
    return null;
  }, [
    busy,
    canOptimize,
    isBus,
    buses.length,
    busPassengers.length,
    busDestination,
    drivers.length,
    passengers.length,
    activeDrivers.length,
    activePassengers.length,
    destination,
    capacity,
    direction,
    homeHoursOk,
    pax16,
    pax18,
    drv16,
    drv18,
    cap16,
    cap18,
  ]);

  const invalidateRoutes = () => {
    if (isBus) {
      setBusRoutes([]);
      setBusStations([]);
      setBusMetrics(null);
    } else {
      setRoutes([]);
      setMetrics(null);
    }
    setSelectedRouteKey("");
    setSelectedPassengerId("");
  };

  const onMapClick = useCallback(
    (ll: LatLng) => {
      if (activeRoutes.length > 0) return; // بعد از Optimize نقشه فقط برای انتخاب مسیر است
      setError(null);
      setEditTarget(null);
      const name = draftName.trim() || null;
      if (isBus) {
        if (mode === "driver") {
          setBuses((prev) => [
            ...prev,
            { id: nextId("b", prev), lat: ll.lat, lng: ll.lng, name },
          ]);
          setDraftName("");
        } else if (mode === "passenger") {
          if (busPassengers.length >= buses.length * BUS_CAPACITY) {
            const msg = `ظرفیت تکمیل است — حداکثر ${BUS_CAPACITY} مسافر برای هر اتوبوس.`;
            setError(msg);
            setHint(msg);
            return;
          }
          setBusPassengers((prev) => [
            ...prev,
            { id: nextId("p", prev), lat: ll.lat, lng: ll.lng, name },
          ]);
          setDraftName("");
        } else {
          setBusDestination(ll);
        }
        return;
      }
      const base = {
        lat: ll.lat,
        lng: ll.lng,
        name,
        trip_legs: draftLegs,
        ...(needsDepartHour(draftLegs) ? { depart_hour: departHour } : {}),
      };
      if (mode === "driver") {
        setDrivers((prev) => [
          ...prev,
          { id: nextId("d", prev), ...base },
        ]);
        setDraftName("");
      } else if (mode === "passenger") {
        const blocked = passengerCapacityBlockReason(
          drivers,
          passengers,
          draftLegs,
          departHour,
        );
        if (blocked) {
          setError(blocked);
          setHint(blocked);
          return;
        }
        setPassengers((prev) => [
          ...prev,
          { id: nextId("p", prev), ...base },
        ]);
        setDraftName("");
      } else if (direction === "to_work") {
        setDestination(ll);
      }
    },
    [
      mode,
      activeRoutes.length,
      isBus,
      buses.length,
      busPassengers.length,
      direction,
      departHour,
      draftLegs,
      draftName,
      drivers,
      passengers,
    ],
  );

  const selectDriver = (key: string) => {
    if (activeRoutes.length === 0) {
      // قبل از Optimize: انتخاب راننده/اتوبوس برای حذف
      if (key) setEditTarget({ kind: "driver", id: key });
      return;
    }
    setSelectedRouteKey(key);
    setSelectedPassengerId("");
    setEditTarget(null);
    setHint(null);
  };

  const selectPassenger = (passengerId: string) => {
    if (activeRoutes.length === 0) {
      if (passengerId) setEditTarget({ kind: "passenger", id: passengerId });
      return;
    }
    const route = activeRoutes.find((r) =>
      r.passenger_ids.includes(passengerId),
    );
    if (!route) return;
    setSelectedRouteKey(routeKey(route));
    setSelectedPassengerId(passengerId);
    setEditTarget(null);
    setHint(null);
  };

  const removeDriver = (id: string) => {
    if (isBus) {
      setBuses((prev) => prev.filter((d) => d.id !== id));
      setHint(`اتوبوس ${id} حذف شد.`);
    } else {
      setDrivers((prev) => prev.filter((d) => d.id !== id));
      setHint(`راننده ${id} حذف شد.`);
    }
    if (editTarget?.kind === "driver" && editTarget.id === id) {
      setEditTarget(null);
    }
    invalidateRoutes();
    setError(null);
  };

  const removePassenger = (id: string) => {
    if (isBus) {
      setBusPassengers((prev) => prev.filter((p) => p.id !== id));
    } else {
      setPassengers((prev) => prev.filter((p) => p.id !== id));
    }
    if (editTarget?.kind === "passenger" && editTarget.id === id) {
      setEditTarget(null);
    }
    invalidateRoutes();
    setError(null);
    setHint(`مسافر ${id} حذف شد.`);
  };

  const removeEditTarget = () => {
    if (!editTarget) return;
    if (editTarget.kind === "driver") removeDriver(editTarget.id);
    else removePassenger(editTarget.id);
  };

  const patchPoint = (
    kind: "driver" | "passenger",
    id: string,
    patch: Partial<Point>,
  ) => {
    if (isBus) {
      const apply = (prev: Point[]) =>
        prev.map((p) => (p.id === id ? { ...p, ...patch } : p));
      if (kind === "driver") setBuses(apply);
      else setBusPassengers(apply);
      invalidateRoutes();
      setError(null);
      return;
    }
    if (kind === "passenger") {
      const current = passengers.find((p) => p.id === id);
      if (current) {
        const next: Point = { ...current, ...patch };
        const others = passengers.filter((p) => p.id !== id);
        const legs = (next.trip_legs ?? "both") as TripLegs;
        const hour = (
          next.depart_hour === 16 || next.depart_hour === 18
            ? next.depart_hour
            : departHour
        ) as DepartHour;
        const blocked = passengerCapacityBlockReason(
          drivers,
          others,
          legs,
          hour,
        );
        if (blocked) {
          setError(blocked);
          setHint(blocked);
          return;
        }
      }
    }
    const apply = (prev: Point[]) =>
      prev.map((p) => (p.id === id ? { ...p, ...patch } : p));
    if (kind === "driver") setDrivers(apply);
    else setPassengers(apply);
    invalidateRoutes();
    setError(null);
  };

  const switchFleet = (next: FleetMode) => {
    if (next === fleet) return;
    setFleet(next);
    setSelectedRouteKey("");
    setSelectedPassengerId("");
    setEditTarget(null);
    setError(null);
    setMode("driver");
    setHint(
      next === "bus"
        ? "حالت اتوبوس: مبدأ اتوبوس و مسافرها جدا از تاکسی هستند. ظرفیت هر اتوبوس ۴۴ نفر."
        : "حالت تاکسی: راننده و مسافر تاکسی.",
    );
  };

  const setTripDirection = (dir: TripDirection) => {
    // مسیرهای هر جهت جدا می‌مانند؛ فقط نمایش عوض می‌شود
    setDirection(dir);
    setDraftLegs(dir);
    setSelectedPassengerId("");
    setEditTarget(null);
    setError(null);
    if (mode === "destination" && dir === "to_home") setMode("passenger");
    const label = dir === "to_home" ? "برگشت" : "رفت";

    skipNextAutosave.current = true;
    if (dir === "to_home") {
      setDestination((prev) => prev ?? DEMO_DESTINATION);
      setDrivers((prev) => ensureReturnHours(prev, departHour));
      setPassengers((prev) => ensureReturnHours(prev, departHour));
    }

    const shown =
      dir === "to_home" ? routesHome : routesWork;
    setSelectedRouteKey(shown[0] ? routeKey(shown[0]) : "");

    const nDrv = drivers.filter((d) => participatesIn(d.trip_legs, dir)).length;
    const nPax = passengers.filter((p) =>
      participatesIn(p.trip_legs, dir),
    ).length;
    setHint(
      shown.length > 0
        ? `جهت «${label}»: ${shown.length} مسیر ذخیره‌شده. برای تخصیص جدید دوباره Optimize بزنید.`
        : nDrv > 0 && nPax > 0
          ? `جهت «${label}»: ${nDrv} راننده و ${nPax} مسافر فعال — Optimize بزنید (جدا از جهت دیگر).`
          : nDrv === 0
            ? `جهت «${label}»: راننده‌ای با «${label}/هر دو» نیست.`
            : `جهت «${label}»: مسافری با «${label}/هر دو» نیست.`,
    );
    setSaveStatus(
      shown.length > 0
        ? `نمایش مسیرهای «${label}» (${shown.length})`
        : `آمادهٔ Optimize «${label}»`,
    );
  };

  const clearRoutesOnly = () => {
    invalidateRoutes();
    setError(null);
    setHint("مسیرها پاک شد — می‌توانید نقاط را ویرایش کنید و دوباره Optimize بزنید.");
  };

  const clearAll = () => {
    if (isBus) {
      setBuses([]);
      setBusPassengers([]);
      setBusDestination(null);
      setBusRoutes([]);
      setBusStations([]);
      setBusMetrics(null);
      clearLocalBusScenario();
      void clearBusScenarioOnApi();
      setHint("صفحه اتوبوس پاک شد — سناریو «اتوبوس» هم از دیتابیس پاک می‌شود.");
    } else {
      setDrivers([]);
      setPassengers([]);
      setDestination(direction === "to_home" ? DEMO_DESTINATION : null);
      setRoutesWork([]);
      setRoutesHome([]);
      setMetricsWork(null);
      setMetricsHome(null);
      const label = direction === "to_home" ? "برگشت" : "رفت";
      setHint(`صفحه پاک شد — سناریو «${label}» هم از دیتابیس پاک می‌شود.`);
      void clearScenarioOnApi(direction);
    }
    setError(null);
    setSelectedRouteKey("");
    setSelectedPassengerId("");
    setEditTarget(null);
    setSaveStatus(null);
  };

  const loadDemo = () => {
    if (isBus) {
      const demo = buildBusIsfahanDemo(7);
      setBuses(demo.buses);
      setBusPassengers(demo.passengers);
      setBusDestination(demo.destination);
      setBusRoutes([]);
      setBusStations([]);
      setBusMetrics(null);
      setHint(
        "دمو اتوبوس: ۲۳ اتوبوس · ۱۰۰۰ مسافر پراکنده در اصفهان، خمینی‌شهر، نجف‌آباد، شاهین‌شهر، فلاورجان، مبارکه و اطراف.",
      );
    } else {
      const demo = buildIsfahanDemo(42, direction);
      setDrivers(demo.drivers);
      setPassengers(demo.passengers);
      setDestination(demo.destination);
      setDirection(demo.direction);
      setRoutesWork([]);
      setRoutesHome([]);
      setMetricsWork(null);
      setMetricsHome(null);
      setHint(
        direction === "to_home"
          ? "دمو برگشت: نیمی از راننده‌ها و مسافرها ساعت ۱۶، نیمی ساعت ۱۸."
          : null,
      );
    }
    setError(null);
    setSelectedRouteKey("");
    setSelectedPassengerId("");
    setEditTarget(null);
  };

  const qualityHint =
    QUALITY_OPTIONS.find((q) => q.id === quality)?.hint ?? "";

  // دکمه Optimize → تاکسی: /optimize | اتوبوس: /optimize-bus
  const runOptimize = async (resetStations = false) => {
    if (!activeDestination || !canOptimize) return;
    if (isBus) {
      const bFix = dedupeById(buses);
      const pFix = dedupeById(busPassengers);
      if (bFix.removed || pFix.removed) {
        setBuses(bFix.points);
        setBusPassengers(pFix.points);
        setError(
          "شناسه تکراری در لیست بود و پاک شد. یک‌بار دیگر Optimize را بزنید.",
        );
        return;
      }
      setBusy(true);
      setError(null);
      setSelectedRouteKey("");
      setSelectedPassengerId("");
      try {
        const res = await optimizeBusRoutes(
          bFix.points,
          pFix.points,
          activeDestination,
          {
            resetStations,
            stations: resetStations ? [] : busStations,
          },
        );
        if (res.status !== "ok") {
          setBusRoutes([]);
          setBusStations([]);
          setBusMetrics(res.metrics);
          setError(res.message ?? "مسئله نشدنی است");
        } else {
          setBusRoutes(res.routes);
          setBusStations(res.stations);
          setBusMetrics(res.metrics);
          setHint(
            res.metrics.stations_locked
              ? `اتوبوس: ${res.stations.length} ایستگاه قفل · ${res.metrics.buses_used} اتوبوس — مختصات ایستگاه حفظ شد.`
              : `اتوبوس: ${res.stations.length} ایستگاه · ${res.metrics.buses_used} اتوبوس فعال — در دیتابیس ذخیره شد.`,
          );
          setSaveStatus("Optimize «اتوبوس» ذخیره شد ✓");
          if (res.routes[0]) setSelectedRouteKey(routeKey(res.routes[0]));
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setBusy(false);
      }
      return;
    }

    const dFix = dedupeById(drivers);
    const pFix = dedupeById(passengers);
    if (dFix.removed || pFix.removed) {
      setDrivers(dFix.points);
      setPassengers(pFix.points);
      setHint(
        `${dFix.removed + pFix.removed} مورد با شناسه تکراری حذف شد؛ دوباره Optimize بزنید.`,
      );
      setError(
        "شناسه تکراری در لیست بود و پاک شد. یک‌بار دیگر Optimize را بزنید.",
      );
      return;
    }
    // برای برگشت: ساعت را کامل کن؛ مسیر از صفر با تخصیص جدید ساخته می‌شود
    let dPoints = dFix.points;
    let pPoints = pFix.points;
    if (direction === "to_home") {
      dPoints = ensureReturnHours(dPoints, departHour);
      pPoints = ensureReturnHours(pPoints, departHour);
      setDrivers(dPoints);
      setPassengers(pPoints);
    }
    const nActiveD = dPoints.filter((d) =>
      participatesIn(d.trip_legs, direction),
    ).length;
    const nActiveP = pPoints.filter((p) =>
      participatesIn(p.trip_legs, direction),
    ).length;
    if (nActiveD < 1 || nActiveP < 1) {
      setError(
        direction === "to_home"
          ? "برای برگشت حداقل یک راننده و یک مسافر با مسیر «برگشت» یا «هر دو» لازم است."
          : "برای رفت حداقل یک راننده و یک مسافر با مسیر «رفت» یا «هر دو» لازم است.",
      );
      return;
    }

    setBusy(true);
    setError(null);
    setSelectedRouteKey("");
    setSelectedPassengerId("");
    setRoutes([]); // مسیر قبلی را نگه ندار
    try {
      const res = await optimizeRoutes(
        dPoints,
        pPoints,
        activeDestination,
        quality,
        direction,
      );
      if (res.status !== "ok") {
        setRoutes([]);
        setMetrics(res.metrics);
        setError(res.message ?? "مسئله نشدنی است");
      } else {
        setRoutes(res.routes);
        setMetrics(res.metrics);
        const title = direction === "to_home" ? "برگشت" : "رفت";
        setHint(
          `تخصیص جدید «${title}» ساخته شد (${res.routes.length} مسیر) و ذخیره شد. روی ماشین یا مسافر کلیک کنید.`,
        );
        setSaveStatus(`Optimize «${title}» — تخصیص جدید ذخیره شد ✓`);
        if (res.routes[0]) {
          setSelectedRouteKey(routeKey(res.routes[0]));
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
            {isBus
              ? `اتوبوس · یک ایستگاه · ظرفیت ${BUS_CAPACITY}`
              : direction === "to_home"
                ? "برگشت · مورچه‌خورت → منزل مسافر → منزل راننده"
                : "تاکسی · Multi-Depot VRP · ظرفیت ۳"}
          </p>
          {dbOnline !== null && (
            <p
              className={`mt-2 text-[11px] ${
                dbOnline ? "text-teal-400" : "text-amber-400"
              }`}
            >
              {dbOnline
                ? isBus
                  ? "دیتابیس: متصل · سناریو «اتوبوس»"
                  : "دیتابیس: متصل"
                : "دیتابیس: قطع — ذخیره روی فایل/مرورگر"}
            </p>
          )}
        </header>

        {!selectedRoute && (
          <>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => switchFleet("taxi")}
                className={`rounded-lg px-2 py-2 text-xs font-bold transition disabled:opacity-50 ${
                  fleet === "taxi"
                    ? "bg-teal-600 text-white"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                تاکسی
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => switchFleet("bus")}
                className={`rounded-lg px-2 py-2 text-xs font-bold transition disabled:opacity-50 ${
                  fleet === "bus"
                    ? "bg-violet-600 text-white"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                اتوبوس
              </button>
            </div>

            {!isBus && (
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setTripDirection("to_work")}
                  className={`rounded-lg px-2 py-2 text-xs font-bold transition disabled:opacity-50 ${
                    direction === "to_work"
                      ? "bg-teal-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  مسیر رفت (به محل کار)
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setTripDirection("to_home")}
                  className={`rounded-lg px-2 py-2 text-xs font-bold transition disabled:opacity-50 ${
                    direction === "to_home"
                      ? "bg-amber-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  مسیر برگشت (به منزل)
                </button>
              </div>
            )}

            <div
              className={`grid gap-2 ${
                isBus || direction !== "to_home" ? "grid-cols-3" : "grid-cols-2"
              }`}
            >
              {(
                (
                  isBus
                    ? [
                        ["driver", "اتوبوس"],
                        ["passenger", "مسافر"],
                        ["destination", "مقصد"],
                      ]
                    : direction === "to_home"
                      ? [
                          ["driver", "راننده"],
                          ["passenger", "مسافر/منزل"],
                        ]
                      : [
                          ["driver", "راننده"],
                          ["passenger", "مسافر"],
                          ["destination", "مقصد"],
                        ]
                ) as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMode(m)}
                  className={`rounded-lg px-2 py-2 text-sm font-semibold transition ${
                    mode === m
                      ? isBus
                        ? "bg-violet-600 text-white"
                        : "bg-teal-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="space-y-2 rounded-lg border border-slate-700 bg-slate-900/40 p-3">
              <p className="text-xs font-bold text-slate-200">
                مشخصات ثبت بعدی (
                {mode === "driver"
                  ? isBus
                    ? "اتوبوس"
                    : "راننده"
                  : mode === "passenger"
                    ? "مسافر"
                    : "مقصد"}
                )
              </p>
              {(mode === "driver" || mode === "passenger") && (
                <>
                  <input
                    type="text"
                    value={draftName}
                    onChange={(e) => setDraftName(e.target.value)}
                    placeholder={
                      mode === "driver"
                        ? isBus
                          ? "نام اتوبوس / راننده اتوبوس"
                          : "نام خودرو / راننده"
                        : "نام مسافر"
                    }
                    className="w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-teal-500"
                  />
                  {!isBus && (
                    <>
                      <p className="text-[11px] text-slate-400">مسیر استفاده</p>
                      <div className="grid grid-cols-3 gap-1">
                        {TRIP_LEGS_OPTIONS.map((o) => (
                          <button
                            key={o.id}
                            type="button"
                            onClick={() => setDraftLegs(o.id)}
                            className={`rounded-lg px-1 py-2 text-[11px] font-bold ${
                              draftLegs === o.id
                                ? "bg-teal-600 text-white"
                                : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            {o.label}
                          </button>
                        ))}
                      </div>
                      {needsDepartHour(draftLegs) && (
                        <div className="grid grid-cols-2 gap-2">
                          {([16, 18] as const).map((h) => (
                            <button
                              key={h}
                              type="button"
                              onClick={() => setDepartHour(h)}
                              className={`rounded-lg px-2 py-2 text-sm font-bold ${
                                departHour === h
                                  ? "bg-amber-500 text-black"
                                  : "bg-slate-800 text-slate-300"
                              }`}
                            >
                              ساعت برگشت {h}
                            </button>
                          ))}
                        </div>
                      )}
                      <p className="text-[11px] text-slate-500">
                        پیش‌فرض مسیر = جهت پنل (
                        {direction === "to_home" ? "برگشت" : "رفت"}). روی نقشه
                        کلیک کنید تا ثبت شود.
                      </p>
                    </>
                  )}
                  {isBus && (
                    <p className="text-[11px] text-slate-500">
                      روی نقشه کلیک کنید تا ثبت شود. هر اتوبوس به یک ایستگاه
                      می‌رود (ظرفیت {BUS_CAPACITY}).
                    </p>
                  )}
                </>
              )}
              {!isBus && direction === "to_home" && (
                <p className="text-[11px] text-amber-100/80">
                  مبدأ: {DEMO_DESTINATION_LABEL} · فعال برای برگشت — راننده ۱۶:{" "}
                  {drv16} · ۱۸: {drv18} · مسافر ۱۶: {pax16}/{cap16} · ۱۸:{" "}
                  {pax18}/{cap18}
                </p>
              )}
            </div>

            <div className="grid grid-cols-3 gap-2 text-center">
              <Stat
                label={isBus ? "اتوبوس" : "راننده"}
                value={isBus ? buses.length : drivers.length}
              />
              <Stat
                label="مسافر"
                value={isBus ? busPassengers.length : passengers.length}
              />
              <Stat
                label="اسلات باقی"
                value={Math.max(0, slotsLeft)}
                warn={slotsLeft < 0}
              />
            </div>
            <p className="text-[11px] text-slate-500">
              {isBus
                ? `${buses.length} اتوبوس · ${busPassengers.length} مسافر · ظرفیت کل ${capacity} (هر اتوبوس ${BUS_CAPACITY})`
                : `فعال در این جهت: ${activeDrivers.length} راننده · ${activePassengers.length} مسافر — کمتر از ۳ مسافر برای هر خودرو مجاز است؛ خودرو بدون مسافر مسیر نمی‌گیرد (خاکستری).`}
            </p>

            {((isBus ? buses.length : drivers.length) > 0 ||
              (isBus ? busPassengers.length : passengers.length) > 0) && (
              <div className="space-y-2 rounded-lg border border-slate-700 bg-slate-900/50 p-3">
                <p className="text-xs font-bold text-slate-300">
                  جستجو / ویرایش / حذف
                </p>
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="جستجوی نام یا شناسه…"
                  className="w-full rounded-lg border border-slate-600 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-teal-500"
                />

                {editingPoint && editTarget && (
                  <div className="space-y-2 rounded-lg border border-teal-800/60 bg-teal-950/30 p-2">
                    <p className="text-[11px] font-bold text-teal-200">
                      ویرایش{" "}
                      {editTarget.kind === "driver"
                        ? isBus
                          ? "اتوبوس"
                          : "خودرو"
                        : "مسافر"}{" "}
                      {editingPoint.id}
                    </p>
                    <input
                      type="text"
                      value={editingPoint.name ?? ""}
                      onChange={(e) =>
                        patchPoint(editTarget.kind, editingPoint.id, {
                          name: e.target.value,
                        })
                      }
                      placeholder="نام"
                      className="w-full rounded-lg border border-slate-600 bg-slate-950 px-2 py-1.5 text-sm text-white outline-none focus:border-teal-500"
                    />
                    {!isBus && (
                    <div className="grid grid-cols-3 gap-1">
                      {TRIP_LEGS_OPTIONS.map((o) => (
                        <button
                          key={o.id}
                          type="button"
                          onClick={() => {
                            const patch: Partial<Point> = { trip_legs: o.id };
                            if (!needsDepartHour(o.id)) {
                              patch.depart_hour = null;
                            } else if (
                              editingPoint.depart_hour !== 16 &&
                              editingPoint.depart_hour !== 18
                            ) {
                              patch.depart_hour = departHour;
                            }
                            patchPoint(editTarget.kind, editingPoint.id, patch);
                          }}
                          className={`rounded px-1 py-1.5 text-[10px] font-bold ${
                            (editingPoint.trip_legs ?? "both") === o.id
                              ? "bg-teal-600 text-white"
                              : "bg-slate-800 text-slate-300"
                          }`}
                        >
                          {o.label}
                        </button>
                      ))}
                    </div>
                    )}
                    {!isBus && needsDepartHour(editingPoint.trip_legs) && (
                      <div className="grid grid-cols-2 gap-1">
                        {([16, 18] as const).map((h) => (
                          <button
                            key={h}
                            type="button"
                            onClick={() =>
                              patchPoint(editTarget.kind, editingPoint.id, {
                                depart_hour: h,
                              })
                            }
                            className={`rounded px-2 py-1.5 text-xs font-bold ${
                              editingPoint.depart_hour === h
                                ? "bg-amber-500 text-black"
                                : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            ساعت {h}
                          </button>
                        ))}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={removeEditTarget}
                      className="w-full rounded-md bg-red-800/80 px-2 py-1.5 text-[11px] font-bold text-white hover:bg-red-700"
                    >
                      حذف این مورد
                    </button>
                  </div>
                )}

                {filteredDrivers.length > 0 && (
                  <div>
                    <p className="mb-1 text-[11px] font-semibold text-slate-400">
                      {isBus ? "اتوبوس‌ها" : "خودروها"} ({filteredDrivers.length})
                    </p>
                    <ul className="max-h-32 space-y-1 overflow-y-auto text-xs">
                      {filteredDrivers.map((d) => (
                        <li
                          key={d.id}
                          className={`flex items-center justify-between gap-2 rounded px-2 py-1 ${
                            editTarget?.kind === "driver" &&
                            editTarget.id === d.id
                              ? "bg-teal-900/60 text-teal-100"
                              : "bg-slate-800/80 text-slate-300"
                          }`}
                        >
                          <button
                            type="button"
                            className="min-w-0 flex-1 truncate text-right hover:text-white"
                            onClick={() =>
                              setEditTarget({ kind: "driver", id: d.id })
                            }
                          >
                            {pointLabel(d)}
                            {!isBus && (
                              <>
                                {" · "}
                                {tripLegsLabel(d.trip_legs)}
                                {d.depart_hour != null
                                  ? ` · ${d.depart_hour}`
                                  : ""}
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            title={`حذف ${pointLabel(d)}`}
                            onClick={() => removeDriver(d.id)}
                            className="shrink-0 rounded px-1.5 py-0.5 text-red-300 hover:bg-red-950 hover:text-red-200"
                          >
                            ×
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {filteredPassengers.length > 0 && (
                  <div>
                    <p className="mb-1 text-[11px] font-semibold text-slate-400">
                      مسافرها ({filteredPassengers.length})
                    </p>
                    <ul className="max-h-32 space-y-1 overflow-y-auto text-xs">
                      {filteredPassengers.map((p) => (
                        <li
                          key={p.id}
                          className={`flex items-center justify-between gap-2 rounded px-2 py-1 ${
                            editTarget?.kind === "passenger" &&
                            editTarget.id === p.id
                              ? "bg-teal-900/60 text-teal-100"
                              : "bg-slate-800/80 text-slate-300"
                          }`}
                        >
                          <button
                            type="button"
                            className="min-w-0 flex-1 truncate text-right hover:text-white"
                            onClick={() =>
                              setEditTarget({ kind: "passenger", id: p.id })
                            }
                          >
                            {pointLabel(p)}
                            {!isBus && (
                              <>
                                {" · "}
                                {tripLegsLabel(p.trip_legs)}
                                {p.depart_hour != null
                                  ? ` · ${p.depart_hour}`
                                  : ""}
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            title={`حذف ${pointLabel(p)}`}
                            onClick={() => removePassenger(p.id)}
                            className="shrink-0 rounded px-1.5 py-0.5 text-red-300 hover:bg-red-950 hover:text-red-200"
                          >
                            ×
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {searchQuery &&
                  filteredDrivers.length === 0 &&
                  filteredPassengers.length === 0 && (
                    <p className="text-[11px] text-amber-300">نتیجه‌ای نیست.</p>
                  )}
              </div>
            )}

            <div className="text-xs text-slate-400">
              ظرفیت:{" "}
              <span
                className={withinCapacity ? "text-teal-400" : "text-amber-400"}
              >
                {isBus
                  ? `حداکثر ${BUS_CAPACITY} مسافر / اتوبوس (${busPassengers.length}/${capacity || 0})`
                  : direction === "to_home"
                    ? `حداکثر ۳ نفر/راننده · ۱۶: ${pax16}/${cap16} (${drv16} خودرو) · ۱۸: ${pax18}/${cap18} (${drv18} خودرو)`
                    : `حداکثر ۳ مسافر / خودرو (${activePassengers.length}/${capacity || 0}) — کمتر هم مجاز`}
              </span>
              {" · "}
              {direction === "to_home" && !isBus ? "مبدأ" : "مقصد"}:{" "}
              <span
                className={
                  activeDestination ? "text-teal-400" : "text-amber-400"
                }
              >
                {!activeDestination
                  ? "ندارد"
                  : Math.abs(activeDestination.lat - DEMO_DESTINATION.lat) <
                        1e-4 &&
                      Math.abs(activeDestination.lng - DEMO_DESTINATION.lng) <
                        1e-4
                    ? DEMO_DESTINATION_LABEL
                    : "تعیین شد"}
              </span>
            </div>

            {!isBus && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-slate-300">
                  کیفیت حل
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {QUALITY_OPTIONS.map((q) => (
                    <button
                      key={q.id}
                      type="button"
                      disabled={busy}
                      onClick={() => setQuality(q.id)}
                      className={`rounded-lg px-2 py-2 text-xs font-bold transition disabled:opacity-50 ${
                        quality === q.id
                          ? q.id === "ultra"
                            ? "bg-amber-600 text-white"
                            : "bg-teal-600 text-white"
                          : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                      }`}
                      title={q.hint}
                    >
                      {q.label}
                    </button>
                  ))}
                </div>
                <p
                  className={`text-[11px] ${
                    quality === "ultra" ? "text-amber-300" : "text-slate-500"
                  }`}
                >
                  {qualityHint}
                </p>
              </div>
            )}

            <button
              type="button"
              disabled={!canOptimize}
              onClick={() => void runOptimize(false)}
              title={optimizeBlockedReason ?? undefined}
              className={`rounded-xl px-4 py-3 text-sm font-bold text-white transition disabled:cursor-not-allowed disabled:bg-slate-700 disabled:text-slate-400 ${
                isBus
                  ? "bg-violet-600 enabled:hover:bg-violet-500"
                  : "bg-teal-600 enabled:hover:bg-teal-500"
              }`}
            >
              {busy
                ? isBus
                  ? "در حال خوشه‌بندی و تخصیص اتوبوس…"
                  : quality === "ultra"
                    ? "در حال جستجوی بهترین مسیر… (حداکثر حدود ۳۰ دقیقه — صفحه را نبندید)"
                    : quality === "precise"
                      ? "در حال حل دقیق… (حدود ۲–۳ دقیقه)"
                      : quality === "fast"
                        ? "در حال حل سریع…"
                        : "در حال حل… (حدود ۱ دقیقه)"
                : activeRoutes.length > 0
                  ? "Optimize دوباره"
                  : isBus
                    ? "Optimize — ایستگاه و مسیر اتوبوس"
                    : "Optimize — محاسبه مسیرها"}
            </button>

            {isBus && (
              <button
                type="button"
                disabled={!canOptimize || busy}
                onClick={() => void runOptimize(true)}
                title="ایستگاه‌ها از نو روی خیابان اصلی ساخته می‌شوند"
                className="rounded-xl border border-violet-500/60 bg-transparent px-4 py-3 text-sm font-bold text-violet-200 transition enabled:hover:bg-violet-950/50 disabled:cursor-not-allowed disabled:border-slate-700 disabled:text-slate-500"
              >
                بازنشانی ایستگاه‌ها
              </button>
            )}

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
              {isBus
                ? "دمو اتوبوس · ۲۳ اتوبوس / ۱۰۰۰ مسافر"
                : "دمو اصفهان · ۹۰ راننده / ۲۷۰ مسافر"}
            </button>

            <button
              type="button"
              onClick={clearAll}
              className="rounded-xl border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              پاک کردن صفحه
            </button>

            {saveStatus && (
              <p className="text-[11px] text-teal-400/90">
                {saving ? "در حال ذخیره…" : saveStatus}
              </p>
            )}
            <p className="text-[11px] text-slate-500">
              {isBus
                ? "ذخیره خودکار فعال است — نقاط و مسیر اتوبوس در دیتابیس با عنوان «اتوبوس» ثبت می‌شوند (جدا از تاکسی)."
                : `ذخیره جدا: مسیر «رفت» فقط در رفت، مسیر «برگشت» (با ساعت ۱۶/۱۸) فقط در برگشت. Optimize هر جهت جداگانه است.`}
            </p>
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

        {geomLoading && !selectedRoute && (
          <p className="rounded-lg border border-amber-700/50 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
            در حال بارگذاری مسیرهای جاده‌ای (OSRM)…
          </p>
        )}

        {/* انتخاب وسیله — کنترل اصلی */}
        {activeRoutes.length > 0 && (
          <section className="space-y-2 rounded-xl border border-teal-700/50 bg-teal-950/30 p-3">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={clearRoutesOnly}
                className="rounded-lg border border-slate-600 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
              >
                ویرایش نقاط
              </button>
            </div>
            {saveStatus && (
              <p className="text-[11px] text-teal-300">
                {saving ? "در حال ذخیره…" : saveStatus}
              </p>
            )}
            <label className="block text-sm font-bold text-teal-200">
              {isBus ? "انتخاب اتوبوس / مسیر" : "انتخاب راننده / مسیر"}
            </label>
            <select
              className="w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-3 text-sm text-white outline-none focus:border-teal-500"
              value={selectedRouteKey}
              onChange={(e) => selectDriver(e.target.value)}
            >
              <option value="">— همه مسیرها —</option>
              {activeRoutes.map((r) => {
                const vehicles = isBus ? buses : drivers;
                const paxList = isBus ? busPassengers : passengers;
                const drv = vehicles.find((d) => d.id === r.driver_id);
                const paxNames = r.passenger_ids
                  .map((pid) => {
                    const p = paxList.find((x) => x.id === pid);
                    return p ? pointLabel(p) : pid;
                  })
                  .join(", ");
                return (
                  <option key={routeKey(r)} value={routeKey(r)}>
                    {drv ? pointLabel(drv) : r.driver_id}
                    {r.depart_hour != null ? ` · ساعت ${r.depart_hour}` : ""} (
                    {isBus
                      ? `${r.passenger_ids.length} مسافر`
                      : paxNames}
                    ) · {fmtKm(r.distance_m)}
                  </option>
                );
              })}
            </select>
            <label className="mt-2 block text-sm font-bold text-teal-200">
              یا انتخاب مسافر
            </label>
            <select
              className="w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-3 text-sm text-white outline-none focus:border-teal-500"
              value={selectedPassengerId}
              onChange={(e) => {
                const pid = e.target.value;
                if (!pid) {
                  setSelectedPassengerId("");
                  return;
                }
                selectPassenger(pid);
              }}
            >
              <option value="">— انتخاب مسافر —</option>
              {activeRoutes.flatMap((r) =>
                r.passenger_ids.map((pid, i) => {
                  const paxList = isBus ? busPassengers : passengers;
                  const vehicles = isBus ? buses : drivers;
                  const p = paxList.find((x) => x.id === pid);
                  const drv = vehicles.find((d) => d.id === r.driver_id);
                  return (
                    <option key={`${routeKey(r)}-${pid}`} value={pid}>
                      {p ? pointLabel(p) : pid}
                      {r.depart_hour != null
                        ? ` · ساعت ${r.depart_hour}`
                        : ""}{" "}
                      · {drv ? pointLabel(drv) : r.driver_id}
                      {!isBus ? ` · توقف ${i + 1}` : ""}
                    </option>
                  );
                }),
              )}
            </select>
            <p className="text-[11px] text-slate-400">
              روی ماشین یا مسافر روی نقشه هم می‌توانید کلیک کنید.
            </p>
          </section>
        )}

        {/* جزئیات مسیر انتخاب‌شده */}
        {selectedRoute && (
          <section className="space-y-3 rounded-xl border-2 border-pink-400 bg-pink-950/50 p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-bold text-pink-200">
                {selectedPassengerId
                  ? `مسیر مسافر ${selectedPassengerId}`
                  : isBus
                    ? "فقط این اتوبوس"
                    : "فقط این راننده"}
              </h2>
              <button
                type="button"
                className="rounded-md bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
                onClick={() => {
                  setSelectedRouteKey("");
                  setSelectedPassengerId("");
                }}
              >
                نمایش همه
              </button>
            </div>

            <div className="rounded-lg bg-black/40 px-3 py-3">
              <div className="text-[11px] text-slate-400">
                {isBus ? "نام اتوبوس" : "نام راننده"}
              </div>
              <div className="text-2xl font-bold text-teal-300">
                {selectedRoute.driver_id}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                مسافت: {fmtKm(selectedRoute.distance_m)}
                {selectedRoute.depart_hour != null
                  ? ` · حرکت ساعت ${selectedRoute.depart_hour}`
                  : ""}
                {isBus
                  ? ` · ${selectedRoute.passenger_ids.length} مسافر`
                  : ""}
              </div>
              {selectedPassengerId && (
                <div className="mt-2 rounded-md bg-pink-900/50 px-2 py-1 text-xs text-pink-100">
                  انتخاب‌شده از مسافر:{" "}
                  <span className="font-bold">{selectedPassengerId}</span>
                </div>
              )}
            </div>

            <div>
              <div className="mb-2 text-sm font-bold text-pink-200">
                {isBus ? "مسافرهای این ایستگاه" : "مسافرهای این راننده"}
              </div>
              <ul className="space-y-2">
                {selectedRoute.passenger_ids.map((pid, i) => (
                  <li key={pid}>
                    <button
                      type="button"
                      onClick={() => selectPassenger(pid)}
                      className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-base text-white transition ${
                        selectedPassengerId === pid
                          ? "bg-pink-600 ring-2 ring-pink-300"
                          : "bg-black/30 hover:bg-black/50"
                      }`}
                    >
                      <span className="flex h-8 w-8 items-center justify-center rounded-full bg-pink-500 text-sm font-bold">
                        {i + 1}
                      </span>
                      <span className="font-bold">{pid}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-lg bg-red-950/50 px-3 py-2 text-sm text-red-200">
              {isBus
                ? "مسیر: مبدأ اتوبوس → ایستگاه → مقصد"
                : direction === "to_home"
                  ? "مبدأ: شهرک صنعتی مورچه‌خورت → منزل مسافرها"
                  : "مقصد: شهرک صنعتی مورچه‌خورت"}
            </div>
            {geomLoading && (
              <p className="text-[11px] text-amber-300">
                در حال بارگذاری مسیر جاده‌ای…
              </p>
            )}
            {!geomLoading && selectedRoute.path_is_road && (
              <p className="text-[11px] text-teal-300">مسیر جاده‌ای واقعی</p>
            )}
          </section>
        )}

        {(isBus ? busMetrics : metrics) && !selectedRoute && (
          <section className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
            <h2 className="text-sm font-bold text-slate-200">متریک‌ها</h2>
            <MetricRow
              label="مجموع مسافت"
              value={fmtKm(
                (isBus ? busMetrics! : metrics!).total_distance_m,
              )}
            />
            <MetricRow
              label="میانگین مسیر"
              value={fmtKm((isBus ? busMetrics! : metrics!).mean_distance_m)}
            />
            <MetricRow
              label="بیشینه مسیر"
              value={fmtKm((isBus ? busMetrics! : metrics!).max_distance_m)}
            />
            <MetricRow
              label="زمان حل"
              value={`${(isBus ? busMetrics! : metrics!).solve_time_sec.toFixed(2)} s`}
            />
            {isBus && busMetrics && (
              <>
                <MetricRow
                  label="ایستگاه‌ها"
                  value={String(busMetrics.station_count)}
                />
                <MetricRow
                  label="اتوبوس فعال"
                  value={String(busMetrics.buses_used)}
                />
              </>
            )}
            <MetricRow
              label="هندسه مسیر"
              value={
                (isBus ? busMetrics! : metrics!).road_geometry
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
          destination={activeDestination}
          depotLabel={
            !isBus && direction === "to_home"
              ? `مبدأ: ${DEMO_DESTINATION_LABEL}`
              : `مقصد: ${DEMO_DESTINATION_LABEL}`
          }
          routes={mapRoutes}
          stations={mapStations}
          allRoutes={activeRoutes}
          selectedRouteKey={selectedRouteKey || null}
          selectedPassengerId={selectedPassengerId || null}
          editTargetId={editTarget?.id ?? null}
          vehicleLabel={isBus ? "اتوبوس" : "راننده"}
          onSelectDriver={(id) => selectDriver(id ?? "")}
          onSelectPassenger={selectPassenger}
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
