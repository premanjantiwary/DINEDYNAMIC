# DineDynamic — Budget-First Dining, Table Booking & Group Outing Platform

> **Positioning:** *"Discover your place. Decide your budget. Book your experience. Dine together."*  
> **Initial Focus:** Dehradun, Uttarakhand (Rajpur Road, Mussoorie Diversion, Graphic Era, Clock Tower)

## What It Does
DineDynamic is a dine-in discovery, table reservation, group dining, and pre-arrival ordering platform where a user's per-person budget is enforced as a strict mathematical invariant (`combo_cost + GST <= budgetPaise`).

## Key Features
- **Budget-First Discovery & Combos:** Strict per-person budget filtering (`₹100`, `₹150`, `₹200`, `₹300`, `₹500`, `₹1,000`, or custom slider) with tax-aware (`Incl. GST` / `+GST`) combo recommendations and a **Build Custom Meal** builder.
- **Experience & Vibe Filters:** Combine views (Mountain, Valley, River, City), ambience, seating, occasions, and Veg-only filters.
- **Interactive Table Holds & Seating Areas:** Real-time table map (`Free / Held / Booked`), 5-minute atomic holds (`db.atomic_lock()`), hold expiration, deposit tiers with no-show reliability guards, and seating zone photo galleries.
- **Group Dining, 3-Venue Vote & Split-Bill:** Create group sessions, shortlist 3 budget-matching cafes for friends to vote on, manage individual carts, and split bills (equal, item-wise, or custom).
- **Pre-Arrival Kitchen Sync:** Optional advance payment and manual **"I'm 15m / 20m / 30m away"** ETA triggers for hill-road connectivity where GPS is unreliable.
- **Full-Screen Dining Passport & Loyalty:** Leaflet + OpenStreetMap view with airport markers (visited dark, unvisited outlined), live plane location marker, OTP-verified visit stamps, order history, and tier progress.
- **Side-by-Side Cafe Comparison:** Compare up to 3 cafes on rating, combo price, amount left, distance, free tables, hours, and seating.
- **Restaurant Owner Dashboard (`/owner.html`):** Manage tables, seating photos, menus, 1-click 3-package celebration publish, free direct booking links (`/?venue=<id>`), and kitchen prep.

## Architecture
```text
goal one/
├── server.py                  # ThreadingHTTPServer, REST APIs, Knapsack & Booking engine
├── db.py                      # SQLite KV persistence + in-memory cache + db.atomic_lock()
├── app/
│   ├── config.py              # Environment loader & runtime configuration
│   └── security.py            # PBKDF2 password hashing & HMAC-SHA256 session tokens
├── public/
│   ├── css/design.css         # Shared monochrome DESIGN.md tokens & layout shell
│   ├── index.html             # Customer discovery, booking, group dining, passport & comparison
│   ├── owner.html             # Partner restaurant dashboard
│   ├── legal.html             # Privacy, cancellation & refund policies
│   └── dev.html               # Developer master console
├── tests/
│   └── test_core_booking_otp_loyalty.py
└── test_*.py                  # Domain regression test suites
```

## Setup & Running Locally
1. **Requirements:** Python 3.10+ (standard library + `scikit-learn`/`numpy`/`joblib` if using `ml_engine.py`, listed in `requirements.txt`).
2. **Environment:** Copy `.env.example` to `.env` and set your secrets:
   ```powershell
   copy .env.example .env
   ```
3. **Start the server:**
   ```powershell
   python server.py
   ```
4. Open `http://localhost:5000/` (Customer App), `http://localhost:5000/owner.html` (Owner Dashboard), or `http://localhost:5000/legal.html` (Policies).

## Environment Variables (`.env.example`)
| Variable | Description |
|---|---|
| `PORT` | HTTP server port (default `5000`) |
| `LIVE_AUTH_MODE` | `true` hides `devOtp` from API responses; `false` returns `devOtp` for local testing |
| `DINEDYNAMIC_DEV_KEY` | Master key for `/api/auth/dev-login` and `/api/dev/*` (ephemeral random key generated if unset) |
| `DINEDYNAMIC_SESSION_SECRET` | HMAC-SHA256 secret for signing session cookies (ephemeral random key generated if unset) |
| `GMAIL_SMTP_USER`, `GMAIL_SMTP_PASS`, `GMAIL_SMTP_HOST`, `GMAIL_SMTP_PORT` | Optional Gmail SMTP credentials for live email OTP delivery |
| `FAST2SMS_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` | Optional SMS gateway credentials for phone OTP delivery |

## Running Tests
```powershell
python -m py_compile server.py db.py app\config.py app\security.py
python tests\test_core_booking_otp_loyalty.py
python test_advanced_booking.py
python test_celebrations.py
python test_seating_photos.py
python test_phase3_phase4.py
python test_phase7_8_9.py
```

## Known Limitations
- **Single-Node Concurrency:** Hold/booking atomicity uses an in-process `threading.RLock` (`db.atomic_lock()`) backed by SQLite `kv_store`; scaling to multiple worker processes requires migrating to PostgreSQL row/exclusion locks (`schema.sql`).
- **Payment Gateway & OTP Delivery:** Live UPI settlement and SMS/email OTP delivery require configuring production Razorpay webhook secrets and SMTP/SMS keys in `.env`; without them, payment flows run in sandbox/simulated mode.
- **Legacy Prototype Files:** `apple_airbnb_hybrid.html` and `src/*.ts` are early prototype artifacts not executed by `server.py`.
