# Driver Route Optimizer

بهینه‌سازی تخصیص مسافر و مسیریابی رانندگان با Google OR-Tools (Multi-Depot VRP).

## مسئله

- N راننده با مبدأ مستقل، دقیقاً 3N مسافر
- ظرفیت هر خودرو: 3
- مقصد مشترک برای همه
- مسیر: `Driver Start → P1 → P2 → P3 → Destination`
- تابع هدف: کمینه مجموع مسافت جاده‌ای
- Near Assignment سخت (Haversine): `k = 6 → 10 → 15 → 25 → همه`
- ماتریس هزینه: OSRM `/table?annotations=distance` با fallback `Haversine × 1.3`

## معماری

| سرویس | پورت | تکنولوژی |
|-------|------|----------|
| API   | 3847 | Python FastAPI + OR-Tools |
| Web   | 3848 | React + TypeScript + Vite + Leaflet + Tailwind |

مرکز پیش‌فرض نقشه: اصفهان `(32.6546, 51.6680)`.

در UI دکمهٔ **«دمو اصفهان · ۹۰ راننده / ۲۷۰ مسافر»** سناریوی تست کامل را بارگذاری می‌کند؛ مقصد مشترک **شهرک صنعتی مورچه‌خورت** `(33.0554, 51.5065)`.

## پیش‌نیازها

- Python 3.11+
- Node.js 20+
- (اختیاری) OSRM؛ اگر نباشد فاصله تقریبی در UI با برچسب `approximate` نشان داده می‌شود

## اجرای سریع (Windows)

دو ترمینال PowerShell:

```powershell
# ترمینال 1 — API
cd E:\Projects\Driver
.\scripts\run-api.ps1

# ترمینال 2 — Web
cd E:\Projects\Driver
.\scripts\run-web.ps1
```

یا یکجا:

```powershell
cd E:\Projects\Driver
.\scripts\local-up.ps1
```

سپس باز کنید: http://localhost:3848

## اجرای سریع (Linux / macOS / Git Bash)

```bash
bash scripts/local-up.sh
```

## تست‌ها

```powershell
cd E:\Projects\Driver
.\scripts\run-tests.ps1
```

یا:

```bash
cd apps/api
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q
```

پوشش تست: geometry، Near، feasibility matching، solver کوچک، و endpoint `/optimize`.

## متغیرهای محیطی

| متغیر | پیش‌فرض | توضیح |
|-------|---------|--------|
| `OSRM_URL` | `http://router.project-osrm.org` | پایه URL سرویس OSRM |
| `SOLVER_TIME_LIMIT_SEC` | `30` | سقف زمان GUIDED_LOCAL_SEARCH |

## API

- `GET /health`
- `POST /optimize`

```json
{
  "drivers": [{"id": "d1", "lat": 35.7, "lng": 51.4}],
  "passengers": [
    {"id": "p1", "lat": 35.71, "lng": 51.41},
    {"id": "p2", "lat": 35.72, "lng": 51.42},
    {"id": "p3", "lat": 35.73, "lng": 51.43}
  ],
  "destination": {"lat": 33.0554, "lng": 51.5065}
}
```

قبل از Optimize باید `1 ≤ |P| ≤ 3 × |D|` باشد (مسافر کمتر از ظرفیت مجاز است؛ بیشتر از ظرفیت `422`).
طریقه اجرا:


پنجره ۱ — API

cd /d E:\Projects\Driver\apps\api
.venv\Scripts\activate.bat
uvicorn app.main:app --host 0.0.0.0 --port 3847 --reload
اگر .venv ندارید، اول این‌ها را بزنید:


cd /d E:\Projects\Driver\apps\api
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 3847 --reload
این پنجره را باز بگذارید.

پنجره ۲ — Web

cd /d E:\Projects\Driver\apps\web
npm install
npm run dev -- --port 3848 --host
اگر قبلاً npm install زده‌اید، فقط:


cd /d E:\Projects\Driver\apps\web
npm run dev -- --port 3848 --host
مرورگر
http://localhost:3848



