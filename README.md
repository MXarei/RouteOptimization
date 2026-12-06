# RouteOptimization

بهینه‌سازی تخصیص مسافر و مسیریابی رانندگان با Google OR-Tools (Multi-Depot VRP).

## مسئله

### تاکسی (MDVRP)

- N راننده با مبدأ مستقل، دقیقاً 3N مسافر
- ظرفیت هر خودرو: 3
- مقصد مشترک برای همه
- مسیر: `Driver Start → P1 → P2 → P3 → Destination`
- تابع هدف: کمینه مجموع مسافت جاده‌ای
- Near Assignment سخت (Haversine): `k = 6 → 10 → 15 → 25 → همه`
- ماتریس هزینه: OSRM `/table?annotations=distance` با fallback `Haversine × 1.3`

### اتوبوس

- N اتوبوس، حداکثر `۴۴ × N` مسافر، مقصد مشترک
- pipeline: خوشه‌بندی ظرفیت‌دار (Haversine، چند restart) → انتخاب **همزمان** ایستگاه+اتوبوس با تابع هدف وزن‌دار → مسیر سه‌تایی
- تابع هدف (اولویت دقت، وزن ۲:۱):  
  `۲×Σ(مسافر→ایستگاه) + ۱×(اتوبوس→ایستگاه) + ۱×(ایستگاه→مقصد)`  
  مسیر: `ایستگاه۱ → … → ایستگاه≤۵ → مقصد` (بدون مبدأ منزل). ایستگاه و **کل کریدور اتوبوس** فقط روی خیابان اصلی (نه کوچه). اگر روی شبکهٔ اصلی وصل نشود از کوچه میان‌بر نمی‌زند. Optimize بعدی مختصات ایستگاه را عوض نمی‌کند مگر «بازنشانی ایستگاه‌ها».
- مسیر: `Bus Start → Station → Destination`
- هندسهٔ نقشه از OSRM `/route`؛ متریک فقط وقتی **همه** مسیرها جاده‌ای باشند `distance_source=osrm` می‌شود
- در UI دکمهٔ **«دمو اتوبوس · ۲۳ اتوبوس / ۱۰۰۰ مسافر»** سناریوی پراکندهٔ اصفهان و اطراف را بار می‌کند

## معماری

| سرویس | پورت | تکنولوژی |
|-------|------|----------|
| API   | 8000 | Python FastAPI + OR-Tools |
| Web   | 5173 | React + TypeScript + Vite + Leaflet + Tailwind |

مرکز پیش‌فرض نقشه: اصفهان `(32.6546, 51.6680)`.

در UI دکمهٔ **«دمو اصفهان · ۹۰ راننده / ۲۷۰ مسافر»** سناریوی تست کامل را بارگذاری می‌کند؛ مقصد مشترک **شهرک صنعتی مورچه‌خورت** `(33.0554, 51.5065)`.

## پیش‌نیازها

- Python 3.11+
- Node.js 20+
- (اختیاری) OSRM؛ اگر نباشد فاصله تقریبی در UI با برچسب `approximate` نشان داده می‌شود
- (اختیاری ولی توصیه‌شده) PostgreSQL — اسکریپت راه‌اندازی:

```bat
cd /d E:\Projects\Driver
scripts\setup-db.cmd
```

آدرس پیش‌فرض بعد از Docker:

```text
postgresql://RouteOptimization:RouteOptimization@localhost:5433/RouteOptimization
```

Schema داخل DB هم `RouteOptimization` است (جداول مثل `RouteOptimization.drivers`).

اتصال فعلی API از `apps/api/.env` خوانده می‌شود:

```env
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=Abc#1234
DB_NAME=RouteOptimization
DATABASE_SCHEMA=RouteOptimization
```

نمونه: `apps/api/.env.example`

هنگام Run (`RouteOptimization-Start.bat` / `scripts/start-all.cmd`):
اسکریپت `scripts/ensure_db.py` اگر دیتابیس `DB_NAME` نبود می‌سازد و schema را اعمال می‌کند.
اگر Postgres خاموش باشد، برنامه با JSON fallback بالا می‌آید.

اعمال دستی schema:

```bat
cd /d E:\Projects\Driver
scripts\apply-schema-remote.cmd
```


سپس در venv:

```bat
cd /d E:\Projects\Driver\apps\api
.venv\Scripts\activate.bat
pip install -r requirements.txt
```

جزئیات: `scripts/db/README.md`

## اجرای سریع (Windows)

### یک‌کلیکه (پیشنهادی)

دابل‌کلیک روی:

`E:\Projects\Driver\RouteOptimization-Start.bat`

یا در CMD:

```bat
cd /d E:\Projects\Driver
scripts\start-all.cmd
```

این اسکریپت: venv/پکیج‌ها، schema دیتابیس، API (`8000`) و Web (`5173`) را بالا می‌آورد و مرورگر را باز می‌کند.

### دستی (دو ترمینال)

```bat
cd /d E:\Projects\Driver\apps\api
.venv\Scripts\activate.bat
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bat
cd /d E:\Projects\Driver\apps\web
npm run dev
```

سپس: http://localhost:5173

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

پوشش تست: geometry، Near، feasibility matching، solver کوچک، `/optimize`، و pipeline اتوبوس (`/optimize-bus`، clustering، assignment، station snap).

## متغیرهای محیطی

| متغیر | پیش‌فرض | توضیح |
|-------|---------|--------|
| `OSRM_URL` | `http://router.project-osrm.org` | پایه URL سرویس OSRM |
| `SOLVER_TIME_LIMIT_SEC` | `30` | سقف زمان GUIDED_LOCAL_SEARCH |

## API

- `GET /health`
- `POST /optimize`
- `POST /optimize-bus` — ناوگان اتوبوس (ظرفیت ۴۴، یک ایستگاه per route)
- `GET|PUT|DELETE /scenario-bus` — ذخیره/بارگذاری سناریوی اتوبوس (جدا از تاکسی)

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

ابتدا در ..\apps\api\.env اطلاعات database را وارد نمایید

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



