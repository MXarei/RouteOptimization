import type { LatLng, Point } from "./types";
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
}

/**
 * سناریوی تست اصفهان: 90 راننده + 270 مسافر → شهرک صنعتی مورچه‌خورت.
 * راننده‌ها/مسافرها در محدودهٔ شهری اصفهان؛ مقصد مشترک مورچه‌خورت.
 */
export function buildIsfahanDemo(seed = 42): DemoScenario {
  const rand = mulberry32(seed);
  const drivers: Point[] = [];
  for (let i = 0; i < DEMO_DRIVERS; i++) {
    const p = jitter(rand, ISFAHAN_CENTER, 9);
    drivers.push({ id: `d${i + 1}`, lat: p.lat, lng: p.lng });
  }

  const passengers: Point[] = [];
  for (let i = 0; i < DEMO_PASSENGERS; i++) {
    // نزدیک یکی از راننده‌ها تا Near-k شدنی بماند
    const driver = drivers[i % DEMO_DRIVERS]!;
    const p = jitter(rand, driver, 1.8);
    passengers.push({ id: `p${i + 1}`, lat: p.lat, lng: p.lng });
  }

  return {
    drivers,
    passengers,
    destination: DEMO_DESTINATION,
  };
}
