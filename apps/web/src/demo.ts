import type { LatLng, Point, TripDirection, TripLegs } from "./types";
import { ISFAHAN_CENTER } from "./types";

/** مقصد دمو: شهرک صنعتی مورچه‌خورت (شمال‌غرب اصفهان) */
export const DEMO_DESTINATION: LatLng = {
  lat: 33.0554,
  lng: 51.5065,
};

export const DEMO_DESTINATION_LABEL = "شهرک صنعتی مورچه‌خورت";

const DEMO_DRIVERS = 90;
const DEMO_PASSENGERS = 270;

/** PRNG ساده و تکرارپذیر */
function mulberry32(seed: number) {
  let t = seed >>> 0;
  return () => {
    t += 0x6d2b79f5;
    let r = Math.imul(t ^ (t >>> 15), 1 | t);
    r ^= r + Math.imul(r ^ (r >>> 7), 61 | r);
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

/** جابه‌جایی تقریبی درجه از مرکز (≈ کیلومتر) */
function jitter(
  rand: () => number,
  center: LatLng,
  radiusKm: number,
): LatLng {
  const u = rand();
  const v = rand();
  const r = radiusKm * Math.sqrt(u);
  const theta = 2 * Math.PI * v;
  const dLat = r / 111.32;
  const dLng = r / (111.32 * Math.cos((center.lat * Math.PI) / 180));
  return {
    lat: center.lat + dLat * Math.cos(theta),
    lng: center.lng + dLng * Math.sin(theta),
  };
}

export interface DemoScenario {
  drivers: Point[];
  passengers: Point[];
  destination: LatLng;
  direction: TripDirection;
}

/**
 * سناریوی تست اصفهان: 90 راننده + 270 مسافر → شهرک صنعتی مورچه‌خورت.
 * پیش‌فرض trip_legs = جهت فعلی پنل؛ نام‌های نمونه برای جستجو.
 */
export function buildIsfahanDemo(
  seed = 42,
  direction: TripDirection = "to_work",
): DemoScenario {
  const rand = mulberry32(seed);
  const defaultLegs: TripLegs = direction;
  const drivers: Point[] = [];
  for (let i = 0; i < DEMO_DRIVERS; i++) {
    const p = jitter(rand, ISFAHAN_CENTER, 9);
    const hour = i % 2 === 0 ? 16 : 18;
    const needsHour = defaultLegs === "to_home" || defaultLegs === "both";
    drivers.push({
      id: `d${i + 1}`,
      name: `خودرو ${i + 1}`,
      lat: p.lat,
      lng: p.lng,
      trip_legs: defaultLegs,
      ...(needsHour ? { depart_hour: hour as 16 | 18 } : {}),
    });
  }

  const passengers: Point[] = [];
  for (let i = 0; i < DEMO_PASSENGERS; i++) {
    const hour = i % 2 === 0 ? 16 : 18;
    const needsHour = defaultLegs === "to_home" || defaultLegs === "both";
    const sameHourDrivers = drivers.filter((d) =>
      needsHour ? d.depart_hour === hour : true,
    );
    const driver =
      sameHourDrivers[i % Math.max(1, sameHourDrivers.length)] ??
      drivers[i % DEMO_DRIVERS]!;
    const p = jitter(rand, driver, 1.8);
    passengers.push({
      id: `p${i + 1}`,
      name: `مسافر ${i + 1}`,
      lat: p.lat,
      lng: p.lng,
      trip_legs: defaultLegs,
      ...(needsHour ? { depart_hour: hour as 16 | 18 } : {}),
    });
  }

  return {
    drivers,
    passengers,
    destination: DEMO_DESTINATION,
    direction,
  };
}

/** مراکز پراکندگی مسافر اتوبوس: اصفهان + شهرهای اطراف */
const BUS_DEMO_HUBS: { name: string; center: LatLng; radiusKm: number; weight: number }[] = [
  { name: "مرکز اصفهان", center: { lat: 32.6546, lng: 51.6680 }, radiusKm: 7, weight: 18 },
  { name: "شمال اصفهان", center: { lat: 32.72, lng: 51.67 }, radiusKm: 5, weight: 10 },
  { name: "جنوب اصفهان", center: { lat: 32.58, lng: 51.67 }, radiusKm: 5, weight: 10 },
  { name: "شرق اصفهان", center: { lat: 32.65, lng: 51.78 }, radiusKm: 5, weight: 8 },
  { name: "غرب اصفهان", center: { lat: 32.65, lng: 51.55 }, radiusKm: 5, weight: 8 },
  { name: "خمینی‌شهر", center: { lat: 32.685, lng: 51.537 }, radiusKm: 4, weight: 9 },
  { name: "نجف‌آباد", center: { lat: 32.634, lng: 51.367 }, radiusKm: 5, weight: 10 },
  { name: "شاهین‌شهر", center: { lat: 32.863, lng: 51.553 }, radiusKm: 4.5, weight: 9 },
  { name: "فلاورجان", center: { lat: 32.555, lng: 51.510 }, radiusKm: 4, weight: 6 },
  { name: "مبارکه", center: { lat: 32.346, lng: 51.505 }, radiusKm: 5, weight: 6 },
  { name: "زرین‌شهر", center: { lat: 32.412, lng: 51.377 }, radiusKm: 4, weight: 4 },
  { name: "دولت‌آباد", center: { lat: 32.808, lng: 51.696 }, radiusKm: 3.5, weight: 2 },
];

const BUS_DEMO_BUSES = 23;
const BUS_DEMO_PASSENGERS = 1000;

export interface BusDemoScenario {
  buses: Point[];
  passengers: Point[];
  destination: LatLng;
}

function pickWeightedHub(
  rand: () => number,
): (typeof BUS_DEMO_HUBS)[number] {
  const total = BUS_DEMO_HUBS.reduce((s, h) => s + h.weight, 0);
  let t = rand() * total;
  for (const h of BUS_DEMO_HUBS) {
    t -= h.weight;
    if (t <= 0) return h;
  }
  return BUS_DEMO_HUBS[0]!;
}

/**
 * دمو اتوبوس: ۲۳ اتوبوس + ۱۰۰۰ مسافر پراکنده در اصفهان و شهرهای اطراف → مورچه‌خورت.
 * ظرفیت کل ۲۳×۴۴=۱۰۱۲ ≥ ۱۰۰۰.
 */
export function buildBusIsfahanDemo(seed = 7): BusDemoScenario {
  const rand = mulberry32(seed);

  // اتوبوس‌ها در محدودهٔ شهری/حومه‌ای پخش می‌شوند
  const buses: Point[] = [];
  for (let i = 0; i < BUS_DEMO_BUSES; i++) {
    const hub = BUS_DEMO_HUBS[i % BUS_DEMO_HUBS.length]!;
    const p = jitter(rand, hub.center, Math.max(2, hub.radiusKm * 0.6));
    buses.push({
      id: `b${i + 1}`,
      name: `اتوبوس ${i + 1} · ${hub.name}`,
      lat: p.lat,
      lng: p.lng,
    });
  }

  const passengers: Point[] = [];
  for (let i = 0; i < BUS_DEMO_PASSENGERS; i++) {
    const hub = pickWeightedHub(rand);
    // شعاع بزرگ‌تر تا پراکندگی واقعی‌تر در شهر و اطراف
    const p = jitter(rand, hub.center, hub.radiusKm * (0.7 + rand() * 0.6));
    passengers.push({
      id: `bp${i + 1}`,
      name: `مسافر ${i + 1} · ${hub.name}`,
      lat: p.lat,
      lng: p.lng,
    });
  }

  return {
    buses,
    passengers,
    destination: DEMO_DESTINATION,
  };
}
