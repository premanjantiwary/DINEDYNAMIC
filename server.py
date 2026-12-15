"""
=============================================================================
DINEDYNAMIC: COMPLETE FULL-STACK BACKEND SERVER
Zero-dependency, production-ready Python backend (Python 3.13)
Handles:
  1. Geodetic Distance Calculation (Haversine Formula) in Dehradun
  2. Strict Budget-First Multiple-Choice Knapsack Engine
  3. Real Self-Serve Cafe Owner Onboarding with Scoped Owner Secret Key
  4. Real-Time Menu Document Parsing (PDF / Images) & Automatic Combos
  5. Pre-Existing / Printed Combos Preservation (Appended At Last)
  6. Concurrency-Safe 10-Minute Table Hold Lifecycle with Dynamic OTPs
  7. Check-in Verification API (Preventing Commission Disputes)
  8. Dual-Tier Deletion: Developer Master Console & Owner Self-Serve Delisting
=============================================================================
"""

import http.server
import socketserver
import json
import math
import uuid
import time
import os
import re
import base64
import urllib.parse
import urllib.request
import hashlib
import hmac
import secrets
import smtplib
import threading
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import db
import ml_engine
from app.config import DATA_FILE, DEV_ADMIN_KEY, LIVE_AUTH_MODE, PORT, PUBLIC_DIR, SESSION_SECRET, load_env_file
from app.security import generate_session_token, hash_password, sanitize_user, verify_password, verify_session_token

LOCAL_HOST = os.environ.get("DINEDYNAMIC_HOST", "dinedynamic.localhost").strip() or "dinedynamic.localhost"
SHOW_PLACEHOLDER_PHOTOS = os.environ.get("SHOW_PLACEHOLDER_PHOTOS", "true").strip().lower() not in ("0", "false", "no")

DISH_PLACEHOLDER_RULES = [
    (("paratha",), "/img/placeholders/paratha.webp"),
    (("chai", "tea"), "/img/placeholders/chai.webp"),
    (("lassi", "shake", "cooler", "sangria"), "/img/placeholders/lassi.webp"),
    (("samosa", "chaat", "pakora", "spring roll"), "/img/placeholders/samosa-chaat.webp"),
    (("gulab", "jamun"), "/img/placeholders/gulab-jamun.webp"),
    (("momo", "tingmo", "dumpling"), "/img/placeholders/momos.webp"),
    (("noodle", "thukpa", "chowmein", "maggi", "wai wai"), "/img/placeholders/noodles.webp"),
    (("pasta", "penne", "spaghetti"), "/img/placeholders/pasta.webp"),
    (("toast", "cheese", "panini", "sandwich", "bun", "croissant", "crepe", "breadstick"), "/img/placeholders/sandwich.webp"),
    (("coffee", "espresso", "latte", "brew", "roaster", "carafe"), "/img/placeholders/coffee.webp"),
    (("fries", "wedges"), "/img/placeholders/fries.webp"),
    (("brownie", "muffin", "tart", "crumble", "cake"), "/img/placeholders/brownie.webp"),
    (("platter", "bhature", "fondue", "sizzler", "board", "feast", "hot pot"), "/img/placeholders/platter.webp"),
]


def enrich_dish_with_placeholder(dish):
    out = dict(dish)
    raw_photo = (out.get("photoUrl") or out.get("image") or "").strip()
    raw_photos = [str(p).strip() for p in (out.get("photos") or []) if p]
    real_photo = raw_photo if (raw_photo and not raw_photo.startswith("/img/placeholders/")) else ""
    real_photos = [p for p in raw_photos if not p.startswith("/img/placeholders/")]
    if real_photo or real_photos:
        out["photoSource"] = "owner"
        if not real_photo and real_photos:
            out["photoUrl"] = real_photos[0]
        return out

    name_l = str(out.get("name") or "").lower()
    matched_path = ""
    for keywords, path in DISH_PLACEHOLDER_RULES:
        if any(re.search(r"\b" + re.escape(kw), name_l) for kw in keywords):
            matched_path = path
            break
    out["photoSource"] = "placeholder"
    out["photoUrl"] = matched_path if SHOW_PLACEHOLDER_PHOTOS else ""
    return out


def enrich_menu_placeholders(menu):
    enriched = []
    last_by_cat = {}
    last_overall = ""
    for m in (menu or []):
        d = enrich_dish_with_placeholder(m)
        if d.get("photoSource") == "placeholder" and d.get("photoUrl"):
            cat = str(d.get("category") or d.get("group") or "main").lower()
            if d["photoUrl"] == last_by_cat.get(cat) or d["photoUrl"] == last_overall:
                d["photoUrl"] = ""
            else:
                last_by_cat[cat] = d["photoUrl"]
                last_overall = d["photoUrl"]
        elif d.get("photoSource") == "placeholder":
            cat = str(d.get("category") or d.get("group") or "main").lower()
            last_by_cat[cat] = ""
            last_overall = ""
        enriched.append(d)
    return enriched

# ---------------------------------------------------------------------------
# REAL GMAIL SMTP EMAIL DISPATCHER (Zero-Cost Email Delivery)
# ---------------------------------------------------------------------------
def send_real_email_otp(recipient_email, otp_code):
    """
    Attempts to dispatch real 6-digit OTP to user's physical Gmail inbox.
    Checks environment variables (GMAIL_SMTP_USER, GMAIL_SMTP_PASS) or data_store.json smtpConfig.
    Returns: dict with {"success": bool, "delivered": bool, "method": str, "detail": str}
    """
    try:
        data = load_data()
    except Exception:
        data = {}

    smtp_cfg = data.get("smtpConfig", {})
    smtp_user = os.environ.get("GMAIL_SMTP_USER") or smtp_cfg.get("user")
    smtp_pass = os.environ.get("GMAIL_SMTP_PASS") or smtp_cfg.get("pass")
    smtp_host = os.environ.get("GMAIL_SMTP_HOST") or smtp_cfg.get("host", "smtp.gmail.com")
    smtp_port = int(os.environ.get("GMAIL_SMTP_PORT") or smtp_cfg.get("port", 587))

    if not smtp_user or not smtp_pass:
        return {
            "success": True,
            "delivered": False,
            "method": "instant_dev_channel",
            "detail": "Live Gmail SMTP credentials not yet set. OTP generated and ready for instant verification."
        }

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"🔑 {otp_code} is your DineDynamic Login Code"
        msg["From"] = f"DineDynamic <{smtp_user}>"
        msg["To"] = recipient_email

        text_body = f"Your DineDynamic login verification code is: {otp_code}\nValid for 5 minutes.\nDo not share this code with anyone."
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"></head>
        <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0c0c0e; color: #ffffff; padding: 32px 16px; margin: 0;">
          <div style="max-width: 480px; margin: 0 auto; background: #141419; border: 1px solid rgba(255,255,255,0.1); border-radius: 24px; padding: 32px; box-shadow: 0 20px 40px rgba(0,0,0,0.5);">
            <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 20px;">
              <div style="width: 36px; height: 36px; background: #f59e0b; border-radius: 10px; font-weight: 900; font-size: 20px; color: #000; text-align: center; line-height: 36px;">D</div>
              <span style="font-size: 20px; font-weight: 800; color: #ffffff; letter-spacing: -0.5px;">DineDynamic</span>
            </div>
            <h2 style="font-size: 18px; font-weight: 700; color: #ffffff; margin-top: 0; margin-bottom: 8px;">Login Verification Code</h2>
            <p style="font-size: 13px; color: #a1a1aa; line-height: 1.5; margin-bottom: 24px;">
              Use the single-use verification code below to sign in to your DineDynamic account for <strong>{recipient_email}</strong>.
            </p>
            <div style="background: #08080a; border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 16px; padding: 24px; text-align: center; margin-bottom: 24px;">
              <div style="font-family: 'JetBrains Mono', Consolas, monospace; font-size: 38px; font-weight: 900; letter-spacing: 8px; color: #f59e0b;">{otp_code}</div>
              <p style="font-size: 11px; color: #71717a; margin-top: 8px; margin-bottom: 0;">⏱️ Valid for 5 minutes • Single-use code</p>
            </div>
            <p style="font-size: 11px; color: #71717a; line-height: 1.5; border-top: 1px solid rgba(255,255,255,0.08); padding-top: 16px; margin-bottom: 0;">
              If you did not request this login code, no action is needed. Your account remains completely secure.
            </p>
          </div>
        </body>
        </html>
        """
        msg.attach(MIMEText(text_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(smtp_host, smtp_port, timeout=8) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, [recipient_email], msg.as_string())

        return {
            "success": True,
            "delivered": True,
            "method": "real_gmail_smtp",
            "detail": f"Live verification email successfully sent to {recipient_email}."
        }
    except Exception as e:
        print(f"[SMTP Warning] Live SMTP error ({e}). Falling back to instant verification.")
        return {
            "success": True,
            "delivered": False,
            "method": "smtp_error_fallback",
            "detail": f"SMTP attempt failed ({str(e)})."
        }

# ---------------------------------------------------------------------------
# REAL SMS OTP DISPATCHER (Fast2SMS / Twilio via .env)
# ---------------------------------------------------------------------------
def send_real_sms_otp(phone, otp_code):
    """
    Dispatches real SMS OTP via Fast2SMS or Twilio if configured in .env.
    Returns: dict with {"delivered": bool, "method": str, "detail": str}
    """
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    twilio_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    twilio_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    twilio_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()

    bare_10 = re.sub(r"\D", "", phone)[-10:]

    if fast2sms_key:
        try:
            payload = json.dumps({
                "route": "otp",
                "variables_values": otp_code,
                "numbers": bare_10
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://www.fast2sms.com/dev/bulkV2",
                data=payload,
                headers={
                    "authorization": fast2sms_key,
                    "Content-Type": "application/json"
                }
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                if res.get("return"):
                    return {"delivered": True, "method": "fast2sms", "detail": f"SMS sent to {phone}."}
                return {"delivered": False, "method": "fast2sms_error", "detail": str(res.get("message", "Fast2SMS rejected request"))}
        except Exception as e:
            return {"delivered": False, "method": "fast2sms_error", "detail": str(e)}

    if twilio_sid and twilio_token and twilio_from:
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            data = urllib.parse.urlencode({
                "To": phone,
                "From": twilio_from,
                "Body": f"Your DineDynamic verification code is {otp_code}. Valid for 5 minutes."
            }).encode("utf-8")
            creds = base64.b64encode(f"{twilio_sid}:{twilio_token}".encode("utf-8")).decode("utf-8")
            req = urllib.request.Request(url, data=data, headers={"Authorization": f"Basic {creds}"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status in (200, 201):
                    return {"delivered": True, "method": "twilio", "detail": f"SMS sent to {phone}."}
        except Exception as e:
            return {"delivered": False, "method": "twilio_error", "detail": str(e)}

    return {
        "delivered": False,
        "method": "sms_not_configured",
        "detail": "No live SMS gateway (FAST2SMS_API_KEY or TWILIO_*) configured in .env."
    }

def send_split_notification_sms(phone, message_text):
    """
    Dispatches a split-bill payment request SMS via Fast2SMS (quick route) or Twilio if configured in .env.
    Returns: dict with {"delivered": bool, "method": str, "detail": str}
    """
    fast2sms_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
    twilio_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    twilio_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    twilio_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    bare_10 = re.sub(r"\D", "", phone)[-10:]

    if twilio_sid and twilio_token and twilio_from:
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            data = urllib.parse.urlencode({
                "To": phone,
                "From": twilio_from,
                "Body": message_text
            }).encode("utf-8")
            creds = base64.b64encode(f"{twilio_sid}:{twilio_token}".encode("utf-8")).decode("utf-8")
            req = urllib.request.Request(url, data=data, headers={"Authorization": f"Basic {creds}"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status in (200, 201):
                    return {"delivered": True, "method": "twilio_sms", "detail": f"SMS sent to {phone}"}
        except Exception as e:
            return {"delivered": False, "method": "twilio_error", "detail": str(e)}

    if fast2sms_key:
        try:
            payload = json.dumps({
                "route": "q",
                "message": message_text,
                "language": "english",
                "numbers": bare_10
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://www.fast2sms.com/dev/bulkV2",
                data=payload,
                headers={"authorization": fast2sms_key, "Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                if res.get("return"):
                    return {"delivered": True, "method": "fast2sms", "detail": f"SMS sent to {phone}"}
        except Exception as e:
            return {"delivered": False, "method": "fast2sms_error", "detail": str(e)}

    return {"delivered": False, "method": "in_app_and_whatsapp", "detail": "In-app alert active & WhatsApp link ready"}

# ---------------------------------------------------------------------------
# DEHRADUN LOCALITY HUBS & GEODETIC COORDINATES
# ---------------------------------------------------------------------------
DEHRADUN_HUBS = [
    {"id": "clock_tower", "name": "Clock Tower / Paltan Bazar", "lat": 30.3256, "lng": 78.0437, "desc": "Central Dehradun"},
    {"id": "rajpur_road", "name": "Rajpur Road (Jakhan / Pacific Mall)", "lat": 30.3620, "lng": 78.0710, "desc": "Cafe Strip & Shopping"},
    {"id": "graphic_era", "name": "Graphic Era / Subhash Nagar", "lat": 30.2700, "lng": 78.0000, "desc": "University Student Hub"},
    {"id": "clement_town", "name": "Clement Town / Tibetan Colony", "lat": 30.2667, "lng": 78.0167, "desc": "South Dehradun Hub"},
    {"id": "mussoorie_diversion", "name": "Mussoorie Diversion / Malsi", "lat": 30.3800, "lng": 78.0800, "desc": "Foothills & Scenic Views"},
    {"id": "ballupur", "name": "Ballupur / FRI / Prem Nagar", "lat": 30.3340, "lng": 78.0120, "desc": "West Dehradun"}
]

# ---------------------------------------------------------------------------
# INITIAL SEED DATA (Real Dehradun Anchor Cafes)
# Standard: Money is stored as integer paise (1 INR = 100 paise)
# ---------------------------------------------------------------------------
INITIAL_VENUES = [
    {
        "id": "v1",
        "slug": "first-gear-cafe",
        "name": "First Gear Café",
        "tagline": "Clifftop Valley Vista & Himalayan Tea",
        "hubArea": "Mussoorie Road",
        "address": "Khala Gaon, Mussoorie Road, Dehradun",
        "latitude": 30.3842,
        "longitude": 78.0894,
        "phone": "+91 98765 43210",
        "ownerSecret": "OWN-FIRSTGEAR",
        "websiteUrl": "https://instagram.com/firstgearcafe",
        "minSpendPaise": 7000,   # ₹70
        "avgSpendPaise": 13000,  # ₹130
        "billAccuracyScore": 98.5,
        "vibeTags": ["Mountain View", "Rooftop", "Sunset", "Student Budget"],
        "views": ["Mountain view", "Valley view"],
        "ambience": ["Cozy", "Lively"],
        "seatingTypes": ["Rooftop", "Outdoor", "Window seating"],
        "occasions": ["Friends", "Date", "Solo dining"],
        "venueType": "Cafe",
        "openTime": "08:30",
        "closeTime": "22:30",
        "coverImage": "https://images.unsplash.com/photo-1554118811-1e0d58224f24?auto=format&fit=crop&w=800&q=80",
        "menu": [
            {"name": "Mountain Cheese Maggi", "pricePaise": 8000, "group": "main", "rating": 4.6, "isVeg": True, "allergens": ["dairy", "gluten"], "isAvailable": True},
            {"name": "Spicy Wai Wai Bowl", "pricePaise": 7000, "group": "main", "rating": 4.3, "isVeg": True, "allergens": ["gluten"], "isAvailable": True},
            {"name": "Kulhad Masala Chai", "pricePaise": 4000, "group": "beverage", "rating": 4.7, "isVeg": True, "allergens": ["dairy"], "isAvailable": True},
            {"name": "Iced Peach Lemonade", "pricePaise": 6000, "group": "beverage", "rating": 4.4, "isVeg": True, "allergens": [], "isAvailable": True}
        ],
        "menuDocument": {
            "type": "image",
            "name": "FirstGear_Cafe_Official_Menu.jpg",
            "url": "https://images.unsplash.com/photo-1544816155-12df9643f363?auto=format&fit=crop&w=900&q=80"
        },
        "combos": [
            {
                "id": "c-v1-1",
                "title": "Himalayan Hill Station Combo",
                "items": ["Mountain Cheese Maggi", "Kulhad Masala Chai"],
                "totalCostPaise": 12000,
                "affinityScore": 4.5,
                "isPrePrinted": False,
                "badge": "⚡ AI Culinary Match"
            },
            {
                "id": "c-v1-2",
                "title": "Wai Wai Sunset Sips",
                "items": ["Spicy Wai Wai Bowl", "Iced Peach Lemonade"],
                "totalCostPaise": 13000,
                "affinityScore": 4.0,
                "isPrePrinted": False,
                "badge": "⚡ AI Culinary Match"
            },
            {
                "id": "c-v1-printed",
                "title": "Clifftop Maggi & Chai House Combo",
                "items": ["Mountain Cheese Maggi", "Kulhad Masala Chai", "Bun Maska"],
                "totalCostPaise": 14000,
                "affinityScore": 1.0,
                "isPrePrinted": True,
                "badge": "🏷️ Cafe House Combo (Printed on Menu)"
            }
        ]
    },
    {
        "id": "v2",
        "slug": "cafe-canto",
        "name": "Café Canto",
        "tagline": "Aesthetic Study Nook & Artisan Roastery",
        "hubArea": "Rajpur Road",
        "address": "Rajpur Road, Near Jakhan, Dehradun",
        "latitude": 30.3548,
        "longitude": 78.0655,
        "phone": "+91 98765 43211",
        "ownerSecret": "OWN-CANTO88",
        "websiteUrl": "https://cafecanto.in",
        "minSpendPaise": 6000,   # ₹60
        "avgSpendPaise": 11000,  # ₹110
        "billAccuracyScore": 99.2,
        "vibeTags": ["Quiet Study", "Work Friendly", "Aesthetic", "Power Sockets"],
        "views": ["City view"],
        "ambience": ["Aesthetic", "Peaceful", "Cozy"],
        "seatingTypes": ["Indoor", "Window seating"],
        "occasions": ["Solo dining", "Date", "Friends"],
        "venueType": "Cafe",
        "openTime": "09:00",
        "closeTime": "23:00",
        "coverImage": "https://images.unsplash.com/photo-1501339847302-ac426a4a7cbb?auto=format&fit=crop&w=800&q=80",
        "menu": [
            {"name": "Artisanal Garlic Toast", "pricePaise": 6000, "group": "main", "rating": 4.8, "isVeg": True, "allergens": ["gluten", "dairy"], "isAvailable": True},
            {"name": "Classic Grilled Cheese", "pricePaise": 8000, "group": "main", "rating": 4.5, "isVeg": True, "allergens": ["gluten", "dairy"], "isAvailable": True},
            {"name": "Espresso Tonic", "pricePaise": 5000, "group": "beverage", "rating": 4.7, "isVeg": True, "allergens": [], "isAvailable": True},
            {"name": "Classic Cold Brew", "pricePaise": 6000, "group": "beverage", "rating": 4.9, "isVeg": True, "allergens": [], "isAvailable": True}
        ],
        "combos": [
            {
                "id": "c-v2-1",
                "title": "Study Fuel Toast & Cold Brew",
                "items": ["Artisanal Garlic Toast", "Classic Cold Brew"],
                "totalCostPaise": 12000,
                "affinityScore": 4.6,
                "isPrePrinted": False,
                "badge": "⚡ AI Culinary Match"
            },
            {
                "id": "c-v2-2",
                "title": "Espresso & Melt Pair",
                "items": ["Classic Grilled Cheese", "Espresso Tonic"],
                "totalCostPaise": 13000,
                "affinityScore": 4.2,
                "isPrePrinted": False,
                "badge": "⚡ AI Culinary Match"
            }
        ]
    },
    {
        "id": "v3",
        "slug": "the-orchard",
        "name": "The Orchard Lounge",
        "tagline": "Tibetan Garden Haven & Fairy Lights",
        "hubArea": "Dakpatti",
        "address": "Dakpatti, Rajpur, Dehradun",
        "latitude": 30.3950,
        "longitude": 78.0931,
        "phone": "+91 98765 43212",
        "ownerSecret": "OWN-ORCHARD9",
        "websiteUrl": "",
        "minSpendPaise": 13000,  # ₹130
        "avgSpendPaise": 22000,  # ₹220
        "billAccuracyScore": 96.8,
        "vibeTags": ["Garden Dining", "Mountain View", "Romantic", "Sunset Lights"],
        "views": ["Mountain view", "Valley view"],
        "ambience": ["Romantic", "Peaceful", "Aesthetic"],
        "seatingTypes": ["Outdoor", "Private seating", "Balcony"],
        "occasions": ["Date", "Anniversary", "Birthday", "Family"],
        "venueType": "Casual dining",
        "openTime": "11:00",
        "closeTime": "23:30",
        "coverImage": "https://images.unsplash.com/photo-1525610553991-2bede1a236e2?auto=format&fit=crop&w=800&q=80",
        "menu": [
            {"name": "Steamed Tibetan Momos", "pricePaise": 13000, "group": "main", "rating": 4.9, "isVeg": True, "allergens": ["gluten"], "isAvailable": True},
            {"name": "Thukpa Noodle Soup", "pricePaise": 14000, "group": "main", "rating": 4.7, "isVeg": True, "allergens": ["gluten"], "isAvailable": True},
            {"name": "Fresh Ginger Lemon Tea", "pricePaise": 9000, "group": "beverage", "rating": 4.8, "isVeg": True, "allergens": [], "isAvailable": True},
            {"name": "Himalayan Spiced Cooler", "pricePaise": 8000, "group": "beverage", "rating": 4.5, "isVeg": True, "allergens": [], "isAvailable": True}
        ],
        "combos": [
            {
                "id": "c-v3-1",
                "title": "Tibetan Steamed Momos & Ginger Tea",
                "items": ["Steamed Tibetan Momos", "Fresh Ginger Lemon Tea"],
                "totalCostPaise": 22000,
                "affinityScore": 4.8,
                "isPrePrinted": False,
                "badge": "⚡ AI Culinary Match"
            },
            {
                "id": "c-v3-printed",
                "title": "Orchard Garden Sunset Platter Combo",
                "items": ["Steamed Tibetan Momos", "Thukpa Noodle Soup", "Ginger Lemon Tea"],
                "totalCostPaise": 32000,
                "affinityScore": 1.0,
                "isPrePrinted": True,
                "badge": "🏷️ Cafe House Combo (Printed on Menu)"
            }
        ]
    }
]

def load_data():
    data = db.load_data(initial_venues=INITIAL_VENUES)
    data.setdefault("venues", INITIAL_VENUES)
    data.setdefault("reservations", [])
    data.setdefault("payments", [])
    data.setdefault("users", [])
    data.setdefault("sessions", {})
    data.setdefault("otps", {})
    data.setdefault("auditLogs", [])
    data.setdefault("idempotency", {})
    data.setdefault("groups", [])
    data.setdefault("waitlist", [])
    data.setdefault("celebrations", [])
    return data

def save_data(data):
    db.save_data(data)

# ---------------------------------------------------------------------------
# SECURITY: SLIDING-WINDOW RATE LIMITER & AUDIT LOGGING
# ---------------------------------------------------------------------------
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS = {}

SEATING_CATEGORIES = [
    "Window Side", "Corner", "Centre", "Outdoor",
    "Rooftop", "Garden", "Lounge", "Private Seating"
]

_SEATING_MAP = {
    "window": "Window Side", "window seating": "Window Side", "window side": "Window Side",
    "corner": "Corner", "corner seating": "Corner",
    "centre": "Centre", "center": "Centre", "centre seating": "Centre", "center seating": "Centre",
    "outdoor": "Outdoor", "outdoor seating": "Outdoor",
    "rooftop": "Rooftop", "rooftop seating": "Rooftop",
    "garden": "Garden", "garden seating": "Garden",
    "lounge": "Lounge", "lounge seating": "Lounge",
    "private": "Private Seating", "private seating": "Private Seating", "private dining": "Private Seating",
    "indoor": "Centre", "balcony": "Outdoor"
}

SEATING_AREA_DISPLAY_LABELS = {
    "Window Side": "Window Side",
    "Corner": "Corner Seating",
    "Centre": "Centre Seating",
    "Outdoor": "Outdoor Seating",
    "Rooftop": "Rooftop",
    "Garden": "Garden Seating",
    "Lounge": "Lounge",
    "Private Seating": "Private Dining"
}

SEATING_UPLOAD_DIR = os.path.join(PUBLIC_DIR, "uploads", "seating")
MAX_SEATING_PHOTO_BYTES = 5 * 1024 * 1024
ALLOWED_PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _detect_image_ext(raw_bytes):
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return ".webp"
    return None


def validate_and_save_seating_photo(venue_id, file_name, data_url_or_b64, sub_folder="seating"):
    """Validate image extension, magic bytes, and size (<=5MB), then save under public/uploads/<sub_folder>/<venueId>/."""
    if not data_url_or_b64 or not isinstance(data_url_or_b64, str):
        raise ValueError("INVALID_IMAGE: No image payload provided.")
    ext = os.path.splitext(str(file_name or "").strip().lower())[1]
    if ext not in ALLOWED_PHOTO_EXTS:
        raise ValueError("INVALID_FILE_TYPE: Only JPG, JPEG, PNG, and WebP images are supported.")

    payload = data_url_or_b64.strip()
    if payload.startswith("data:"):
        if "," not in payload:
            raise ValueError("INVALID_IMAGE: Malformed data URL.")
        header, b64_part = payload.split(",", 1)
        if not header.startswith("data:image/"):
            raise ValueError("INVALID_FILE_TYPE: Data URL must be an image.")
    else:
        b64_part = payload

    try:
        raw_bytes = base64.b64decode(b64_part, validate=True)
    except Exception:
        raise ValueError("INVALID_IMAGE: Corrupt base64 image data.")

    if len(raw_bytes) < 32:
        raise ValueError("INVALID_IMAGE: Image file is empty or too small.")
    if len(raw_bytes) > MAX_SEATING_PHOTO_BYTES:
        raise ValueError("FILE_TOO_LARGE: Image exceeds maximum allowed size of 5 MB.")

    detected_ext = _detect_image_ext(raw_bytes)
    if not detected_ext:
        raise ValueError("INVALID_IMAGE_BYTES: File contents do not match a valid JPG, PNG, or WebP image.")

    safe_venue = re.sub(r"[^a-zA-Z0-9_-]", "", str(venue_id or "venue")) or "venue"
    safe_sub = "celebrations" if sub_folder == "celebrations" else "seating"
    out_name = f"{safe_sub}_{uuid.uuid4().hex[:12]}{detected_ext}"

    supa_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    supa_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if supa_url and supa_key:
        mime_map = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
        obj_path = f"{safe_sub}/{safe_venue}/{out_name}"
        upload_url = f"{supa_url}/storage/v1/object/dinedynamic-media/{obj_path}"
        req = urllib.request.Request(
            upload_url,
            data=raw_bytes,
            method="POST",
            headers={
                "Authorization": f"Bearer {supa_key}",
                "apikey": supa_key,
                "Content-Type": mime_map.get(detected_ext, "application/octet-stream"),
                "x-upsert": "true",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status in (200, 201):
                    return f"{supa_url}/storage/v1/object/public/dinedynamic-media/{obj_path}", len(raw_bytes)
        except Exception as e:
            print(f"[Supabase Storage Warning] Falling back to local upload: {e}")

    venue_dir = os.path.join(PUBLIC_DIR, "uploads", safe_sub, safe_venue)
    os.makedirs(venue_dir, exist_ok=True)
    out_path = os.path.join(venue_dir, out_name)
    with open(out_path, "wb") as f:
        f.write(raw_bytes)
    return f"/uploads/{safe_sub}/{safe_venue}/{out_name}", len(raw_bytes)


def delete_seating_photo_file(photo_url):
    """Safely remove an uploaded seating photo from Supabase Storage or local SEATING_UPLOAD_DIR."""
    if not photo_url:
        return
    supa_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    supa_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    public_prefix = f"{supa_url}/storage/v1/object/public/dinedynamic-media/"
    if supa_url and supa_key and str(photo_url).startswith(public_prefix):
        obj_path = str(photo_url)[len(public_prefix):]
        del_url = f"{supa_url}/storage/v1/object/dinedynamic-media/{obj_path}"
        req = urllib.request.Request(
            del_url,
            method="DELETE",
            headers={"Authorization": f"Bearer {supa_key}", "apikey": supa_key},
        )
        try:
            urllib.request.urlopen(req, timeout=8)
        except Exception:
            pass
        return
    if not str(photo_url).startswith("/uploads/seating/"):
        return
    rel = str(photo_url).lstrip("/").replace("/", os.sep)
    abs_path = os.path.abspath(os.path.join(PUBLIC_DIR, rel))
    base_abs = os.path.abspath(SEATING_UPLOAD_DIR)
    if abs_path.startswith(base_abs + os.sep) and os.path.isfile(abs_path):
        try:
            os.remove(abs_path)
        except OSError:
            pass


def get_venue_seating_areas(venue, reservations=None, now=None, slot_ts=None, duration_minutes=60, party_size=1):
    """Return seating areas connected to real venue tables, with photos, availability, and charges."""
    tables = get_venue_tables(venue)
    stored_areas = venue.get("seatingAreas") or {}
    now = now or time.time()

    occ_ids = set()
    if reservations is not None:
        check_ts = slot_ts if slot_ts else now
        overlaps = get_overlapping_reservations(reservations, venue.get("id"), check_ts, duration_minutes, now)
        occ_ids = {r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}" for r in overlaps}

    ordered_cats = []
    for t in tables:
        c = t.get("seatingCategory")
        if c and c not in ordered_cats:
            ordered_cats.append(c)
    for c in stored_areas.keys():
        norm_c = _SEATING_MAP.get(str(c).strip().lower(), c)
        if norm_c in SEATING_CATEGORIES and norm_c not in ordered_cats:
            ordered_cats.append(norm_c)

    areas = []
    for cat in ordered_cats:
        meta = stored_areas.get(cat) or {}
        cat_tables = [t for t in tables if t.get("seatingCategory") == cat]
        explicit_ids = meta.get("tableIds")
        if isinstance(explicit_ids, list) and explicit_ids:
            linked_tables = [t for t in tables if t["tableId"] in explicit_ids]
            if not linked_tables:
                linked_tables = cat_tables
        else:
            linked_tables = cat_tables

        avail_tables = [
            t for t in linked_tables
            if not t.get("isBlocked") and t.get("capacity", 2) >= party_size and t["tableId"] not in occ_ids
        ]
        caps = [int(t.get("capacity", 2)) for t in linked_tables]
        cap_range = meta.get("capacityRange") or (
            f"{min(caps)}-{max(caps)} guests" if caps and min(caps) != max(caps)
            else (f"{caps[0]} guests" if caps else "2-4 guests")
        )
        photos = list(meta.get("photos") or [])
        photos.sort(key=lambda p: (0 if p.get("isPrimary") else 1, p.get("createdAt", 0)))
        primary_url = photos[0]["url"] if photos else None
        area_available = bool(meta.get("isAvailable", True)) and len(avail_tables) > 0

        areas.append({
            "id": meta.get("id") or f"sa-{re.sub(r'[^a-z0-9]+', '-', cat.lower()).strip('-')}",
            "category": cat,
            "displayLabel": SEATING_AREA_DISPLAY_LABELS.get(cat, cat),
            "areaName": meta.get("areaName") or SEATING_AREA_DISPLAY_LABELS.get(cat, cat),
            "description": meta.get("description") or f"Dedicated {SEATING_AREA_DISPLAY_LABELS.get(cat, cat).lower().replace(' seating', '')} seating zone.",
            "tableIds": [t["tableId"] for t in linked_tables],
            "availableTableIds": [t["tableId"] for t in avail_tables],
            "totalTables": len(linked_tables),
            "availableCount": len(avail_tables),
            "capacityRange": cap_range,
            "isAvailable": bool(meta.get("isAvailable", True)),
            "hasOpenTables": area_available,
            "isPremium": bool(meta.get("isPremium", False)),
            "extraChargeRupees": int(meta.get("extraChargeRupees") or 0),
            "verified": bool(meta.get("verified", False)),
            "photoSourceBadge": "Restaurant Uploaded Photos",
            "photos": photos,
            "primaryPhotoUrl": primary_url,
            "reportCount": len(meta.get("reports") or [])
        })
    return areas

def get_venue_tables(venue):
    """Return per-table inventory for a venue, synthesizing from tableConfig if not yet customized."""
    if venue.get("tables"):
        return venue["tables"]
    cfg = venue.get("tableConfig") or {}
    two = int(cfg.get("twoSeaters", 3))
    four = int(cfg.get("fourSeaters", 3))
    six = int(cfg.get("sixSeaters", 2))
    raw_cats = venue.get("seatingTypes") or ["Window Side", "Corner", "Centre"]
    cats = []
    for c in raw_cats:
        mapped = _SEATING_MAP.get(str(c).strip().lower(), c)
        if mapped in SEATING_CATEGORIES and mapped not in cats:
            cats.append(mapped)
    if not cats:
        cats = ["Window Side", "Corner", "Centre"]

    capacities = [2] * two + [4] * four + [6] * six
    if not capacities:
        capacities = [2, 2, 2, 4, 4, 4, 6, 6]
    tables = []
    for idx, cap in enumerate(capacities, start=1):
        cat = cats[(idx - 1) % len(cats)]
        tables.append({
            "tableId": f"T-{idx:02d}",
            "tableNum": idx,
            "capacity": cap,
            "seatingCategory": cat,
            "isBlocked": False
        })
    return tables

def get_overlapping_reservations(reservations, venue_id, req_start, duration_minutes, now):
    """Return active reservations for venue_id overlapping [req_start, req_start + duration]."""
    req_end = req_start + (duration_minutes * 60)
    overlaps = []
    for r in reservations:
        if r.get("venueId") != venue_id:
            continue
        if r.get("status") not in ("held", "confirmed", "paid_confirmed", "seated"):
            continue
        if r.get("expiresAt", 0) <= now:
            continue
        r_start = r.get("scheduledAt", r.get("createdAt", now))
        r_end = r_start + (int(r.get("durationMinutes", 60)) * 60)
        if r_start < req_end and req_start < r_end:
            overlaps.append(r)
    return overlaps


OCCASION_CATEGORIES = [
    {"id": "birthday", "name": "Birthday Celebration", "icon": "🎂", "description": "Custom cakes, balloons, candles & reserved celebration tables.", "image": "https://images.unsplash.com/photo-1530103862676-de8c9debad1d?auto=format&fit=crop&w=800&q=80"},
    {"id": "anniversary", "name": "Anniversary", "icon": "🥂", "description": "Romantic candlelight setups, rose petals & curated dinner menus.", "image": "https://images.unsplash.com/photo-1519225421980-715cb0215aed?auto=format&fit=crop&w=800&q=80"},
    {"id": "friends_party", "name": "Friends Party", "icon": "🎉", "description": "Group-friendly platters, music setups & easy per-person bill splits.", "image": "https://images.unsplash.com/photo-1528605248644-14dd04022da1?auto=format&fit=crop&w=800&q=80"},
    {"id": "private_dinner", "name": "Private Dinner", "icon": "🕯️", "description": "Intimate private dining rooms with dedicated service & custom menus.", "image": "https://images.unsplash.com/photo-1414235077428-338989a2e8c0?auto=format&fit=crop&w=800&q=80"},
    {"id": "family", "name": "Family Celebration", "icon": "🏡", "description": "Spacious garden & indoor seating with veg/non-veg family feasts.", "image": "https://images.unsplash.com/photo-1555396273-367ea4eb4db5?auto=format&fit=crop&w=800&q=80"},
]

VALID_CELEBRATION_TRANSITIONS = {
    "draft": {"request_submitted", "awaiting_approval", "cancelled"},
    "request_submitted": {"awaiting_approval", "quotation_sent", "awaiting_advance_payment", "confirmed", "cancelled"},
    "awaiting_approval": {"quotation_sent", "awaiting_advance_payment", "confirmed", "cancelled"},
    "quotation_sent": {"awaiting_customer_confirmation", "quotation_sent", "cancelled"},
    "awaiting_customer_confirmation": {"awaiting_advance_payment", "quotation_sent", "cancelled"},
    "awaiting_advance_payment": {"confirmed", "cancelled"},
    "confirmed": {"preparation_started", "cancelled", "refund_pending"},
    "preparation_started": {"setup_ready", "cancelled", "refund_pending"},
    "setup_ready": {"event_completed", "cancelled", "refund_pending"},
    "event_completed": set(),
    "cancelled": {"refund_pending"},
    "refund_pending": {"refunded"},
    "refunded": set(),
}


def transition_celebration_status(cel, next_status):
    cur = cel.get("status", "request_submitted")
    if cur == next_status:
        return True
    allowed = VALID_CELEBRATION_TRANSITIONS.get(cur, set())
    if next_status not in allowed:
        raise ValueError(f"INVALID_STATUS_TRANSITION: Cannot move from '{cur}' to '{next_status}'.")
    cel["status"] = next_status
    cel.setdefault("statusHistory", []).append({"status": next_status, "at": int(time.time())})
    return True


def get_venue_celebration_config(venue):
    """Return restaurant-configured celebration capabilities, sections, packages, and prices."""
    stored = venue.get("celebrationConfig") or {}
    total_seats = int((venue.get("tableConfig") or {}).get("totalSeats", 28))
    default_occasions = [o["name"] for o in OCCASION_CATEGORIES]
    return {
        "enabled": bool(stored.get("enabled", True)),
        "supportedOccasions": stored.get("supportedOccasions") or default_occasions,
        "supportedBookingTypes": stored.get("supportedBookingTypes") or ["special_table", "private_section", "entire_venue"],
        "maxGuestCapacity": int(stored.get("maxGuestCapacity") or total_seats),
        "minEventHours": int(stored.get("minEventHours") or 2),
        "maxEventHours": int(stored.get("maxEventHours") or 6),
        "depositOptions": stored.get("depositOptions") or [20, 50, 100],
        "defaultDepositPercent": int(stored.get("defaultDepositPercent") or 20),
        "cancellationPolicy": stored.get("cancellationPolicy") or "Free cancellation 24h+ before event; 50% refund 12-24h prior; non-refundable under 12h or no-show.",
        "privateSections": stored.get("privateSections") if stored.get("privateSections") is not None else [
            {"id": "sec-rooftop", "name": "Entire Rooftop", "maxGuests": max(12, total_seats // 2), "minSpendPaise": 800000, "rentalChargePaise": 250000, "available": True},
            {"id": "sec-private", "name": "Private Dining Room", "maxGuests": 14, "minSpendPaise": 500000, "rentalChargePaise": 150000, "available": True},
            {"id": "sec-garden", "name": "Garden Party Area", "maxGuests": max(16, total_seats // 2), "minSpendPaise": 600000, "rentalChargePaise": 180000, "available": True},
        ],
        "entireVenue": stored.get("entireVenue") or {
            "enabled": True,
            "maxGuests": total_seats,
            "minSpendPaise": 1500000,
            "exclusiveChargePaise": 500000,
            "requiresApproval": True,
        },
        "decorations": stored.get("decorations") if stored.get("decorations") is not None else [
            {"id": "dec-romantic", "name": "Romantic Candlelight Setup", "category": "Romantic", "pricePaise": 79900},
            {"id": "dec-birthday", "name": "Birthday Balloon & Banner Setup", "category": "Birthday", "pricePaise": 99900},
            {"id": "dec-anniv", "name": "Anniversary Rose & Fairy Lights", "category": "Anniversary", "pricePaise": 119900},
            {"id": "dec-floral", "name": "Fresh Floral & Petals", "category": "Floral", "pricePaise": 129900},
            {"id": "dec-premium", "name": "Premium Custom Theme Decor", "category": "Premium", "pricePaise": 249900},
        ],
        "cakes": stored.get("cakes") if stored.get("cakes") is not None else [
            {"id": "cake-choc", "name": "Belgian Chocolate Cake (1 kg)", "flavor": "Chocolate", "pricePaise": 85000},
            {"id": "cake-rv", "name": "Red Velvet Cake (1 kg)", "flavor": "Red Velvet", "pricePaise": 95000},
            {"id": "cake-bf", "name": "Classic Black Forest (1 kg)", "flavor": "Black Forest", "pricePaise": 75000},
            {"id": "cake-van", "name": "Vanilla Bean Cream Cake (1 kg)", "flavor": "Vanilla", "pricePaise": 70000},
            {"id": "cake-byo", "name": "Customer-Provided Cake (Corkage)", "flavor": "Customer", "pricePaise": 20000},
        ],
        "flowers": stored.get("flowers") if stored.get("flowers") is not None else [
            {"id": "flw-roses", "name": "Red Roses Bouquet", "pricePaise": 60000},
            {"id": "flw-mixed", "name": "Mixed Seasonal Flowers", "pricePaise": 50000},
            {"id": "flw-custom", "name": "Custom Floral Arrangement", "pricePaise": 150000},
        ],
        "services": stored.get("services") if stored.get("services") is not None else [
            {"id": "srv-photo", "name": "Event Photography", "pricePaise": 250000},
            {"id": "srv-video", "name": "Highlight Videography", "pricePaise": 350000},
            {"id": "srv-led", "name": "LED Name Display", "pricePaise": 60000},
            {"id": "srv-music", "name": "Curated Music Arrangement", "pricePaise": 150000},
            {"id": "srv-msg", "name": "Personalised Message Card", "pricePaise": 15000},
            {"id": "srv-light", "name": "Special Ambient Lighting", "pricePaise": 50000},
        ],
        "foodPackages": stored.get("foodPackages") if stored.get("foodPackages") is not None else [
            {"id": "pkg-std", "name": "Standard Menu Pre-Order", "diet": "Veg & Non-Veg", "pricePerGuestPaise": 35000},
            {"id": "pkg-veg", "name": "Celebration Veg Feast", "diet": "Veg", "pricePerGuestPaise": 55000},
            {"id": "pkg-nonveg", "name": "Celebration Royal Feast", "diet": "Veg & Non-Veg", "pricePerGuestPaise": 75000},
        ],
        "photos": stored.get("photos") or [],
    }


def calculate_celebration_pricing(cfg, booking_type, section_id, guest_count, decor_ids, cake_ids, flower_ids, service_ids, food_pkg_id, deposit_percent=None):
    """Calculate itemized celebration pricing strictly from restaurant-configured prices."""
    venue_charge = 0
    min_spend = 0
    section_obj = None
    if booking_type == "private_section":
        section_obj = next((s for s in cfg["privateSections"] if s["id"] == section_id), None)
        if section_obj:
            venue_charge = int(section_obj.get("rentalChargePaise") or 0)
            min_spend = int(section_obj.get("minSpendPaise") or 0)
    elif booking_type == "entire_venue":
        ev = cfg["entireVenue"]
        venue_charge = int(ev.get("exclusiveChargePaise") or 0)
        min_spend = int(ev.get("minSpendPaise") or 0)

    decor_map = {d["id"]: d for d in cfg["decorations"]}
    cake_map = {c["id"]: c for c in cfg["cakes"]}
    flower_map = {f["id"]: f for f in cfg["flowers"]}
    srv_map = {s["id"]: s for s in cfg["services"]}
    food_map = {p["id"]: p for p in cfg["foodPackages"]}

    decor_items = [decor_map[i] for i in (decor_ids or []) if i in decor_map]
    cake_items = [cake_map[i] for i in (cake_ids or []) if i in cake_map]
    flower_items = [flower_map[i] for i in (flower_ids or []) if i in flower_map]
    srv_items = [srv_map[i] for i in (service_ids or []) if i in srv_map]
    food_pkg = food_map.get(food_pkg_id)

    decor_paise = sum(int(d.get("pricePaise") or 0) for d in decor_items)
    cake_paise = sum(int(c.get("pricePaise") or 0) for c in cake_items)
    flower_paise = sum(int(f.get("pricePaise") or 0) for f in flower_items)
    srv_paise = sum(int(s.get("pricePaise") or 0) for s in srv_items)
    food_paise = (int(food_pkg.get("pricePerGuestPaise") or 0) * guest_count) if food_pkg else 0
    effective_food_or_min = max(food_paise, min_spend) if min_spend > 0 else food_paise

    total_paise = venue_charge + effective_food_or_min + decor_paise + cake_paise + flower_paise + srv_paise
    dep_pct = int(deposit_percent or cfg.get("defaultDepositPercent", 20))
    if dep_pct not in cfg.get("depositOptions", [20, 50, 100]):
        dep_pct = int(cfg.get("defaultDepositPercent", 20))
    advance_paise = math.ceil(total_paise * dep_pct / 100)

    return {
        "venueOrSectionPaise": venue_charge,
        "minSpendPaise": min_spend,
        "foodPaise": effective_food_or_min,
        "decorationPaise": decor_paise,
        "cakePaise": cake_paise,
        "flowersPaise": flower_paise,
        "servicesPaise": srv_paise,
        "totalEstimatedPaise": total_paise,
        "depositPercent": dep_pct,
        "advanceRequiredPaise": advance_paise,
        "selectedItems": {
            "section": section_obj,
            "decorations": decor_items,
            "cakes": cake_items,
            "flowers": flower_items,
            "services": srv_items,
            "foodPackage": food_pkg,
        }
    }


def sanitize_celebration_for_viewer(cel, viewer_role="public"):
    """Strip private surpriseDetails & organiserToken when viewed by invited guests or public."""
    out = dict(cel)
    if viewer_role not in ("organiser", "owner", "dev"):
        out.pop("organiserToken", None)
        if out.get("isSurprise"):
            out["surpriseDetails"] = {"hidden": True, "message": "Surprise details are kept confidential for the organiser and restaurant staff."}
    return out

def assign_table(active_holds, party_size):
    """Assign the lowest free table number and a descriptive label for the party size."""
    occupied = {r.get("tableNum") for r in active_holds if r.get("tableNum")}
    table_num = 1
    while table_num in occupied:
        table_num += 1
    if party_size <= 2:
        label = "Cozy Window"
    elif party_size <= 4:
        label = "Central Booth"
    elif party_size <= 6:
        label = "Terrace Deck"
    else:
        label = "Royal Banquet Table"
    return table_num, f"Table T-{table_num:02d} ({label})"

def expire_stale_holds(reservations, now):
    """Mark expired 'held' reservations as no-show forfeited to the cafe."""
    for r in reservations:
        if r.get("status") == "held" and r.get("expiresAt", 0) < now:
            r["status"] = "expired"
            r["refundStatus"] = "forfeited_to_cafe"
            r["refundPercent"] = 0
            r["policyReason"] = "No-show after 15-minute hold expiry — deposit forfeited to cafe."

def build_session_cookie(token, max_age=2592000):
    return f"session_token={token}; Path=/; Max-Age={max_age}; SameSite=Lax; HttpOnly"

def check_rate_limit(client_ip, bucket="default", limit=60, window_sec=60):
    now = time.time()
    key = f"{bucket}:{client_ip}"
    with _RATE_LOCK:
        hits = [t for t in _RATE_BUCKETS.get(key, []) if t > now - window_sec]
        if len(hits) >= limit:
            _RATE_BUCKETS[key] = hits
            return False
        hits.append(now)
        _RATE_BUCKETS[key] = hits
        return True

def log_audit_event(data, action, actor_role="guest", actor_id=None, target_id=None, details=None):
    logs = data.setdefault("auditLogs", [])
    logs.insert(0, {
        "id": f"aud-{uuid.uuid4().hex[:8]}",
        "action": action,
        "actorRole": actor_role,
        "actorId": actor_id,
        "targetId": target_id,
        "details": details or {},
        "ts": time.time()
    })
    if len(logs) > 500:
        del logs[500:]

# ---------------------------------------------------------------------------
# ALGORITHMIC CORE
# ---------------------------------------------------------------------------
def haversine_distance_km(lat1, lon1, lat2, lon2):
    R = 6371.0 # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(R * c, 2)

CULINARY_RULES = [
    {
        "main_keywords": ["paratha", "roti", "kulcha", "naan", "chhole"],
        "preferred_bevs": ["chai", "tea", "lassi", "chaas", "buttermilk"],
        "bonus": 2.5
    },
    {
        "main_keywords": ["momo", "dimsum", "thukpa", "noodle"],
        "preferred_bevs": ["tea", "soup", "ginger", "lemon", "cooler"],
        "bonus": 2.5
    },
    {
        "main_keywords": ["toast", "sandwich", "burger", "sourdough", "bake"],
        "preferred_bevs": ["coffee", "brew", "latte", "cappuccino", "shake"],
        "bonus": 2.0
    },
    {
        "main_keywords": ["maggi", "wai wai"],
        "preferred_bevs": ["chai", "tea", "lemonade", "coffee"],
        "bonus": 2.0
    }
]

def get_culinary_affinity(main_name, bev_name):
    m_lower = main_name.lower()
    b_lower = bev_name.lower()
    for rule in CULINARY_RULES:
        if any(k in m_lower for k in rule["main_keywords"]):
            if any(b in b_lower for b in rule["preferred_bevs"]):
                return rule["bonus"]
    return 0.0

def generate_cafe_combos(menu_items, printed_combos=None, budget_paise=None):
    """
    Constructs an abundant, variable variety of authentic combos for this specific cafe.
    - Generates 2-item, 3-item, and 4-item combos scaled by budget.
    - Appends any pre-printed combos from the menu card strictly AT LAST.
    - Exact arithmetic: totalCostPaise == sum(item.pricePaise).
    """
    mains = [it for it in menu_items if it.get("group") == "main"]
    bevs = [it for it in menu_items if it.get("group") == "beverage"]
    snacks = [it for it in menu_items if it.get("group") == "snack"]
    desserts = [it for it in menu_items if it.get("group") == "dessert"]

    budget_limit = budget_paise or 35000 # Default ceiling ₹350
    combos = []

    # 1. Top 2-Item Pairings (Main + Bev)
    pairs = []
    for m in mains:
        for b in bevs:
            cost = m["pricePaise"] + b["pricePaise"]
            if cost <= budget_limit:
                affinity = get_culinary_affinity(m["name"], b["name"])
                pairs.append({
                    "title": f"{m['name']} & {b['name']}",
                    "items": [m["name"], b["name"]],
                    "totalCostPaise": cost,
                    "affinityScore": affinity + m.get("rating", 4.0) + b.get("rating", 4.0),
                    "itemCount": 2,
                    "isPrePrinted": False,
                    "badge": "⚡ 2-Item Quick Saver"
                })
    pairs.sort(key=lambda x: (x["affinityScore"], -x["totalCostPaise"]), reverse=True)
    if pairs:
        combos.append(pairs[0])

    # 2. Top 3-Item Meals (Main + Bev + Snack/Dessert)
    triplets = []
    for m in mains:
        for b in bevs:
            affinity = get_culinary_affinity(m["name"], b["name"])
            for s in snacks:
                cost = m["pricePaise"] + b["pricePaise"] + s["pricePaise"]
                if cost <= budget_limit:
                    triplets.append({
                        "title": f"{m['name']} Meal with {s['name']}",
                        "items": [m["name"], b["name"], s["name"]],
                        "totalCostPaise": cost,
                        "affinityScore": affinity + m.get("rating", 4.0) + b.get("rating", 4.0) + s.get("rating", 4.0) + 3.0,
                        "itemCount": 3,
                        "isPrePrinted": False,
                        "badge": "⚡ 3-Item Balanced Feast"
                    })
    triplets.sort(key=lambda x: (x["affinityScore"], -x["totalCostPaise"]), reverse=True)
    if triplets and (budget_limit >= 13000 or len(combos) < 2):
        combos.append(triplets[0])

    # 3. Top 4-Item Grand Feasts (Main + Bev + Snack + Dessert)
    quads = []
    for m in mains:
        for b in bevs:
            affinity = get_culinary_affinity(m["name"], b["name"])
            for s in snacks:
                for d in desserts:
                    cost = m["pricePaise"] + b["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                    if cost <= budget_limit:
                        quads.append({
                            "title": f"Grand Feast: {m['name']} + {s['name']} + {d['name']}",
                            "items": [m["name"], b["name"], s["name"], d["name"]],
                            "totalCostPaise": cost,
                            "affinityScore": affinity + m.get("rating", 4.0) + b.get("rating", 4.0) + s.get("rating", 4.0) + d.get("rating", 4.0) + 6.0,
                            "itemCount": 4,
                            "isPrePrinted": False,
                            "badge": "⚡ 4-Item Royal Feast"
                        })
    quads.sort(key=lambda x: (x["affinityScore"], -x["totalCostPaise"]), reverse=True)
    if quads and budget_limit >= 21000:
        combos.append(quads[0])
    elif len(triplets) > 1 and len(combos) < 3:
        combos.append(triplets[1])
    elif len(pairs) > 1 and len(combos) < 3:
        combos.append(pairs[1])

    # 4. Top 5-Item Gourmet Platters (2 Mains + Bev + Snack + Dessert) for expanded budgets >= ₹450
    if budget_limit >= 45000 and len(mains) >= 2:
        pentas = []
        for i in range(len(mains)):
            for j in range(i + 1, len(mains)):
                m1, m2 = mains[i], mains[j]
                for b in bevs:
                    affinity = get_culinary_affinity(m1["name"], b["name"])
                    for s in snacks:
                        for d in desserts:
                            cost = m1["pricePaise"] + m2["pricePaise"] + b["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                            if cost <= budget_limit:
                                pentas.append({
                                    "title": f"5-Item Gourmet Platter: {m1['name']} & {m2['name']} Feast",
                                    "items": [m1["name"], m2["name"], b["name"], s["name"], d["name"]],
                                    "totalCostPaise": cost,
                                    "affinityScore": affinity + 9.0,
                                    "itemCount": 5,
                                    "isPrePrinted": False,
                                    "badge": "👑 5-Item Gourmet Platter"
                                })
        pentas.sort(key=lambda x: (x["affinityScore"], -x["totalCostPaise"]), reverse=True)
        if pentas:
            combos.append(pentas[0])

    # 5. Top 6-Item Royal Banquets (2 Mains + 2 Bevs + Snack + Dessert) for expanded budgets >= ₹750
    if budget_limit >= 75000 and len(mains) >= 2 and len(bevs) >= 2:
        hexas = []
        for i in range(len(mains)):
            for j in range(i + 1, len(mains)):
                m1, m2 = mains[i], mains[j]
                for bi in range(len(bevs)):
                    for bj in range(bi + 1, len(bevs)):
                        b1, b2 = bevs[bi], bevs[bj]
                        affinity = get_culinary_affinity(m1["name"], b1["name"])
                        for s in snacks:
                            for d in desserts:
                                cost = m1["pricePaise"] + m2["pricePaise"] + b1["pricePaise"] + b2["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                                if cost <= budget_limit:
                                    hexas.append({
                                        "title": f"Royal Couple Banquet: {m1['name']} & {m2['name']} with {b1['name']} & {b2['name']}",
                                        "items": [m1["name"], m2["name"], b1["name"], b2["name"], s["name"], d["name"]],
                                        "totalCostPaise": cost,
                                        "affinityScore": affinity + 13.0,
                                        "itemCount": 6,
                                        "isPrePrinted": False,
                                        "badge": "👑 6-Item Royal Banquet"
                                    })
        hexas.sort(key=lambda x: (x["affinityScore"], -x["totalCostPaise"]), reverse=True)
        if hexas:
            combos.append(hexas[0])

    # 4. Pre-printed / Legacy combos from the cafe's menu card are appended AT LAST
    formatted_printed = []
    if printed_combos:
        for idx, pc in enumerate(printed_combos):
            cost_paise = pc.get("pricePaise") or (int(pc.get("price", 0)) * 100)
            formatted_printed.append({
                "id": f"printed-combo-{idx + 1}",
                "title": pc.get("title") or pc.get("name", "Cafe House Combo"),
                "items": pc.get("items", [pc.get("name", "House Combo")]),
                "totalCostPaise": cost_paise,
                "affinityScore": 1.0,
                "itemCount": len(pc.get("items", [])),
                "isPrePrinted": True,
                "badge": "🏷️ Cafe House Combo (Printed on Menu)"
            })

    return combos + formatted_printed

def solve_knapsack_combo(menu, budget_paise):
    """
    Budget-Adaptive Multi-Item Knapsack Solver:
    - If budget allows (budget >= 22000 paise / ₹220): evaluates 3-item and 4-item feast baskets!
    - If budget allows (budget >= 14000 paise / ₹140): evaluates 3-item balanced baskets!
    - If budget is lower (<= 13000 paise / ₹130): evaluates optimal 2-item pairings.
    Always maximizes culinary affinity + diversity + ratings within budget_paise.
    """
    mains = [item for item in menu if item.get("group") == "main"]
    bevs = [item for item in menu if item.get("group") == "beverage"]
    snacks = [item for item in menu if item.get("group") == "snack"]
    desserts = [item for item in menu if item.get("group") == "dessert"]

    candidates = []

    # 1. Evaluate 2-Item Baskets (Main + Beverage)
    for m in mains:
        for b in bevs:
            cost = m["pricePaise"] + b["pricePaise"]
            if cost <= budget_paise:
                affinity = get_culinary_affinity(m["name"], b["name"])
                score = m.get("rating", 4.0) + b.get("rating", 4.0) + affinity
                candidates.append({
                    "items": [m, b],
                    "totalCostPaise": cost,
                    "score": score,
                    "itemCount": 2,
                    "badge": "⚡ 2-Item Quick Saver"
                })

    # 2. Evaluate 3-Item Baskets (Main + Beverage + Snack or Dessert) - for budget >= ₹130
    if budget_paise >= 13000:
        for m in mains:
            for b in bevs:
                affinity = get_culinary_affinity(m["name"], b["name"])
                for s in snacks:
                    cost = m["pricePaise"] + b["pricePaise"] + s["pricePaise"]
                    if cost <= budget_paise:
                        score = m.get("rating", 4.0) + b.get("rating", 4.0) + s.get("rating", 4.0) + affinity + 3.0
                        candidates.append({
                            "items": [m, b, s],
                            "totalCostPaise": cost,
                            "score": score,
                            "itemCount": 3,
                            "badge": "⚡ 3-Item Balanced Feast"
                        })
                for d in desserts:
                    cost = m["pricePaise"] + b["pricePaise"] + d["pricePaise"]
                    if cost <= budget_paise:
                        score = m.get("rating", 4.0) + b.get("rating", 4.0) + d.get("rating", 4.0) + affinity + 2.8
                        candidates.append({
                            "items": [m, b, d],
                            "totalCostPaise": cost,
                            "score": score,
                            "itemCount": 3,
                            "badge": "⚡ 3-Item Sweet Combo"
                        })

    # 3. Evaluate 4-Item Grand Feasts (Main + Beverage + Snack + Dessert) - for budget >= ₹210
    if budget_paise >= 21000:
        for m in mains:
            for b in bevs:
                affinity = get_culinary_affinity(m["name"], b["name"])
                for s in snacks:
                    for d in desserts:
                        cost = m["pricePaise"] + b["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                        if cost <= budget_paise:
                            score = m.get("rating", 4.0) + b.get("rating", 4.0) + s.get("rating", 4.0) + d.get("rating", 4.0) + affinity + 6.0
                            candidates.append({
                                "items": [m, b, s, d],
                                "totalCostPaise": cost,
                                "score": score,
                                "itemCount": 4,
                                "badge": "⚡ 4-Item Grand Feast"
                            })

    # 4. Evaluate 5-Item Gourmet Platters (2 Mains + Beverage + Snack + Dessert) - for budget >= ₹450
    if budget_paise >= 45000 and len(mains) >= 2:
        for i in range(len(mains)):
            for j in range(i + 1, len(mains)):
                m1, m2 = mains[i], mains[j]
                for b in bevs:
                    affinity = get_culinary_affinity(m1["name"], b["name"])
                    for s in snacks:
                        for d in desserts:
                            cost = m1["pricePaise"] + m2["pricePaise"] + b["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                            if cost <= budget_paise:
                                score = m1.get("rating", 4.0) + m2.get("rating", 4.0) + b.get("rating", 4.0) + s.get("rating", 4.0) + d.get("rating", 4.0) + affinity + 10.0
                                candidates.append({
                                    "items": [m1, m2, b, s, d],
                                    "totalCostPaise": cost,
                                    "score": score,
                                    "itemCount": 5,
                                    "badge": "👑 5-Item Gourmet Platter"
                                })

    # 5. Evaluate 6-Item Royal Banquets (2 Mains + 2 Beverages + Snack + Dessert) - for budget >= ₹750
    if budget_paise >= 75000 and len(mains) >= 2 and len(bevs) >= 2:
        for i in range(len(mains)):
            for j in range(i + 1, len(mains)):
                m1, m2 = mains[i], mains[j]
                for bi in range(len(bevs)):
                    for bj in range(bi + 1, len(bevs)):
                        b1, b2 = bevs[bi], bevs[bj]
                        affinity = get_culinary_affinity(m1["name"], b1["name"])
                        for s in snacks:
                            for d in desserts:
                                cost = m1["pricePaise"] + m2["pricePaise"] + b1["pricePaise"] + b2["pricePaise"] + s["pricePaise"] + d["pricePaise"]
                                if cost <= budget_paise:
                                    score = m1.get("rating", 4.0) + m2.get("rating", 4.0) + b1.get("rating", 4.0) + b2.get("rating", 4.0) + s.get("rating", 4.0) + d.get("rating", 4.0) + affinity + 15.0
                                    candidates.append({
                                        "items": [m1, m2, b1, b2, s, d],
                                        "totalCostPaise": cost,
                                        "score": score,
                                        "itemCount": 6,
                                        "badge": "👑 6-Item Royal Banquet"
                                    })

    if not candidates:
        return None

    # Pick candidate that maximizes score (higher item counts receive diversity bonus)
    candidates.sort(key=lambda x: (x["score"], x["totalCostPaise"]), reverse=True)
    best = candidates[0]
    return {
        "items": best["items"],
        "totalCostPaise": best["totalCostPaise"],
        "itemCount": best["itemCount"],
        "badge": best["badge"],
        "rating": round(best["score"] / best["itemCount"], 1),
        "isAuthenticPairing": True
    }

def get_effective_discount(venue, now_dt=None):
    """
    Determine active discount config for a venue, checking Off-Peak Happy Hour first.
    """
    from datetime import datetime
    now_dt = now_dt or datetime.now()
    hh_cfg = venue.get("happyHourConfig") or {}
    base_cfg = venue.get("discountConfig") or {"enabled": True, "discountPercent": 15, "minSpendPaise": 20000}

    if hh_cfg.get("enabled"):
        start_str = hh_cfg.get("startTime", "14:00")
        end_str = hh_cfg.get("endTime", "17:00")
        now_hhmm = now_dt.strftime("%H:%M")
        weekdays_only = hh_cfg.get("weekdaysOnly", False)
        is_weekday = now_dt.weekday() < 5
        in_window = (start_str <= now_hhmm <= end_str) if start_str <= end_str else (now_hhmm >= start_str or now_hhmm <= end_str)
        if (not weekdays_only or is_weekday) and in_window:
            pct = int(hh_cfg.get("discountPercent", 25))
            min_p = int(hh_cfg.get("minSpendPaise", 15000))
            return {
                "enabled": True,
                "isHappyHour": True,
                "discountPercent": pct,
                "minSpendPaise": min_p,
                "window": f"{start_str} - {end_str}",
                "label": f"⚡ Happy Hour {pct}% OFF ({start_str}–{end_str})"
            }

    return {
        "enabled": bool(base_cfg.get("enabled", True)),
        "isHappyHour": False,
        "discountPercent": int(base_cfg.get("discountPercent", 15)),
        "minSpendPaise": int(base_cfg.get("minSpendPaise", 20000)),
        "window": None,
        "label": None
    }


def parse_menu_document(file_name, file_type, file_data=None):
    """
    100% Self-Hosted DineDynamic Personal ML Menu Scanner:
    Uses local RapidOCR + PyMuPDF + trained TF-IDF Dish Classifier (ml_engine.py).
    Zero external AI API calls.
    """
    extracted_dishes, printed_combos = ml_engine.scan_menu_local(file_name, file_type, file_data)
    _, ml_meta = ml_engine.get_dish_model()
    all_combos = generate_cafe_combos(extracted_dishes, printed_combos) if extracted_dishes else []

    return {
        "success": True,
        "fileName": file_name,
        "fileType": file_type,
        "dishes": extracted_dishes,
        "generatedCombos": [c for c in all_combos if not c.get("isPrePrinted")],
        "printedCombos": [c for c in all_combos if c.get("isPrePrinted")],
        "allCombos": all_combos,
        "scannerMode": "dinedynamic_personal_ml",
        "mlAccuracy": ml_meta.get("accuracy"),
        "message": (
            f"DineDynamic Personal ML scanned {len(extracted_dishes)} dishes from {file_name}!"
            if extracted_dishes
            else f"{file_name} attached! Add your cafe's dishes and prices below."
        )
    }

# ---------------------------------------------------------------------------
# HTTP REQUEST HANDLER
# ---------------------------------------------------------------------------
class DineDynamicHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    # -------------------------------------------------------------------------
    # Core HTTP Helpers (Clean, Idiomatic human logic)
    # -------------------------------------------------------------------------
    def read_json(self):
        """Parse incoming JSON request body safely without repetitive boilerplate."""
        try:
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
        except Exception:
            return {}

    def send_json_response(self, payload, status=200, set_cookie=None):
        """Unified JSON response helper with automatic headers and cookie support."""
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        if set_cookie:
            self.send_header("Set-Cookie", set_cookie)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Dev-Key, Authorization")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def require_owner(self):
        """Enforce authenticated owner (or dev) session; returns (is_dev, venue_id) or None."""
        session = self.get_authenticated_session()
        is_dev = bool(session and session.get("role") == "dev")
        venue_id = session.get("linkedVenueId") if session else None
        if not is_dev and not venue_id:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Owner login required."}, status=403)
            return None
        return is_dev, venue_id

    def require_dev(self, body_or_params=None):
        """Enforce developer session or master dev key; returns True or sends 401."""
        dev_key = ""
        if isinstance(body_or_params, dict):
            raw = body_or_params.get("devKey", "")
            dev_key = raw[0] if isinstance(raw, list) and raw else (raw or "")
        dev_key = dev_key or self.headers.get("X-Dev-Key", "")
        session = self.get_authenticated_session()
        if (session and session.get("role") == "dev") or (dev_key and secrets.compare_digest(dev_key, DEV_ADMIN_KEY)):
            return True
        self.send_json_response({"success": False, "error": "UNAUTHORIZED: Invalid developer master key."}, status=401)
        return False

    def get_authenticated_session(self):
        """Extract and verify active session token from Bearer header or Cookie."""
        token = None
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif "session_token=" in self.headers.get("Cookie", ""):
            match = re.search(r"session_token=([^;]+)", self.headers.get("Cookie", ""))
            if match:
                token = match.group(1).strip()

        if not token or not verify_session_token(token):
            return None

        data = load_data()
        return data.get("sessions", {}).get(token)

    def require_cafe_staff(self, allowed_roles=("owner", "manager", "waiter", "kitchen"), requested_venue_id=None):
        """Enforce authenticated cafe role and strict per-cafe isolation."""
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Staff login required."}, status=401)
            return None
        role = session.get("role")
        is_dev = role == "dev"
        if not is_dev and role not in allowed_roles:
            self.send_json_response({"success": False, "error": f"FORBIDDEN: Role '{role}' cannot access this action."}, status=403)
            return None
        linked_vid = session.get("linkedVenueId")
        if requested_venue_id and not is_dev and linked_vid != requested_venue_id:
            self.send_json_response({"success": False, "error": "FORBIDDEN: You can only access your own cafe."}, status=403)
            return None
        venue_id = requested_venue_id if (is_dev and requested_venue_id) else linked_vid
        if not venue_id and not is_dev:
            self.send_json_response({"success": False, "error": "FORBIDDEN: No cafe linked to this account."}, status=403)
            return None
        return {
            "role": role,
            "venueId": venue_id,
            "staffId": session.get("staffId") or session.get("userId"),
            "staffName": session.get("staffName") or session.get("userName") or role.title(),
            "isDev": is_dev,
        }

    # -------------------------------------------------------------------------
    # REST API Route Dispatchers
    # -------------------------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        routes = {
            "/": self.handle_serve_index,
            "/index.html": self.handle_serve_index,
            "/auth": self.handle_serve_auth,
            "/auth.html": self.handle_serve_auth,
            "/staff": lambda: self.handle_serve_html("staff.html"),
            "/staff.html": lambda: self.handle_serve_html("staff.html"),
            "/api/owner/staff": self.handle_owner_get_staff,
            "/api/staff/dashboard": lambda: self.handle_staff_dashboard(parsed),
            "/api/guest/table-scan": lambda: self.handle_guest_table_scan(parsed),
            "/api/guest/status": lambda: self.handle_guest_status(parsed),
            "/api/venues": lambda: self.handle_get_venues(parsed),
            "/api/locations": self.handle_get_locations,
            "/api/owner/reservations": self.handle_get_owner_reservations,
            "/api/owner/earnings": self.handle_get_owner_earnings,
            "/api/owner/menu": self.handle_get_owner_menu,
            "/api/owner/tables": self.handle_get_owner_tables,
            "/api/owner/seating-areas": self.handle_get_owner_seating_areas,
            "/api/seating-areas": lambda: self.handle_get_seating_areas(parsed),
            "/api/celebrations/occasions": lambda: self.handle_get_celebration_occasions(parsed),
            "/api/celebrations/venue-config": lambda: self.handle_get_celebration_venue_config(parsed),
            "/api/celebrations/status": lambda: self.handle_get_celebration_status(parsed),
            "/api/owner/celebrations": self.handle_get_owner_celebrations,
            "/api/booking/availability": lambda: self.handle_booking_availability(parsed),
            "/api/booking/table-map": lambda: self.handle_booking_table_map(parsed),
            "/api/passport": self.handle_get_passport,
            "/api/dev/venues": lambda: self.handle_get_dev_venues(parsed),
            "/api/dev/ml-status": lambda: self.handle_dev_ml_status(parsed),
            "/api/dev/audit-logs": lambda: self.handle_dev_audit_logs(parsed),
            "/api/reservation/status": lambda: self.handle_get_reservation_status(parsed),
            "/api/reservation/waitlist": lambda: self.handle_get_waitlist(parsed),
            "/api/group/status": lambda: self.handle_get_group_status(parsed),
            "/api/group/invite-preview": lambda: self.handle_group_invite_preview(parsed),
            "/api/group/list": self.handle_group_list,
            "/api/group/chat": lambda: self.handle_group_chat_get(parsed),
            "/api/group/notifications": self.handle_group_notifications,
            "/api/split/status": lambda: self.handle_get_split_status(parsed),
            "/api/auth/me": self.handle_auth_me,
            "/api/auth/smtp-status": self.handle_auth_smtp_status,
        }
        handler = routes.get(parsed.path)
        if handler:
            handler()
        elif parsed.path.startswith("/book/"):
            self.path = "/index.html"
            super().do_GET()
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        routes = {
            "/api/reserve": self.handle_reserve_table,
            "/api/order/calculate-bill": self.handle_calculate_bill,
            "/api/ml/recommend-addons": self.handle_ml_recommend_addons,
            "/api/order/trigger-prep": self.handle_trigger_prep,
            "/api/order/report-delay": self.handle_report_delay,
            "/api/owner/confirm-items": self.handle_owner_confirm_items,
            "/api/owner/menu-toggle": self.handle_owner_menu_toggle,
            "/api/owner/prep-time": self.handle_owner_prep_time,
            "/api/owner/start-cooking": self.handle_owner_start_cooking,
            "/api/owner/kitchen-ready": self.handle_owner_kitchen_ready,
            "/api/owner/register": self.handle_owner_register,
            "/api/owner/parse-menu": self.handle_parse_menu,
            "/api/owner/delete-venue": self.handle_owner_delete_venue,
            "/api/owner/verify-checkin": self.handle_verify_checkin,
            "/api/dev/delete-venue": self.handle_dev_delete_venue,
            "/api/dev/approve-venue": self.handle_dev_approve_venue,
            "/api/dev/ml-retrain": self.handle_dev_ml_retrain,
            "/api/dev/reset-catalog": self.handle_dev_reset_catalog,
            "/api/payment/create-order": self.handle_payment_create_order,
            "/api/payment/verify": self.handle_payment_verify,
            "/api/payment/webhook": self.handle_payment_webhook,
            "/api/split/create": self.handle_create_split,
            "/api/split/mark-paid": self.handle_mark_split_paid,
            "/api/owner/update-discount": self.handle_owner_update_discount,
            "/api/venues/review": self.handle_submit_review,
            "/api/reservation/cancel": self.handle_cancel_reservation,
            "/api/reservation/confirm": self.handle_confirm_reservation,
            "/api/reservation/reschedule": self.handle_reschedule_reservation,
            "/api/reservation/waitlist": self.handle_join_waitlist,
            "/api/owner/booking-decision": self.handle_owner_booking_decision,
            "/api/owner/tables/save": self.handle_owner_tables_save,
            "/api/owner/tables/toggle-block": self.handle_owner_table_toggle_block,
            "/api/owner/seating-areas/save": self.handle_owner_seating_area_save,
            "/api/owner/seating-areas/upload-photo": self.handle_owner_seating_upload_photo,
            "/api/owner/seating-areas/photo-action": self.handle_owner_seating_photo_action,
            "/api/seating-areas/report-photo": self.handle_report_seating_photo,
            "/api/admin/seating-areas/verify-photo": self.handle_admin_verify_seating_photo,
            "/api/celebrations/request": self.handle_celebration_request,
            "/api/celebrations/discover": self.handle_celebration_discover,
            "/api/celebrations/quote-response": self.handle_celebration_quote_response,
            "/api/celebrations/pay-advance": self.handle_celebration_pay_advance,
            "/api/celebrations/cancel": self.handle_celebration_cancel,
            "/api/celebrations/refund": self.handle_celebration_refund,
            "/api/celebrations/invite": self.handle_celebration_invite,
            "/api/celebrations/rsvp": self.handle_celebration_rsvp,
            "/api/owner/celebrations/config": self.handle_owner_celebrations_config,
            "/api/owner/celebrations/upload-photo": self.handle_owner_celebrations_upload_photo,
            "/api/owner/celebrations/decision": self.handle_owner_celebrations_decision,
            "/api/owner/celebrations/quote": self.handle_owner_celebrations_quote,
            "/api/owner/seat-reservation": self.handle_owner_seat_reservation,
            "/api/group/create": self.handle_create_group,
            "/api/group/plan": self.handle_create_group_plan,
            "/api/group/vote": self.handle_vote_group_venue,
            "/api/group/finalize-vote": self.handle_finalize_group_vote,
            "/api/group/join": self.handle_join_group,
            "/api/group/leave": self.handle_leave_group,
            "/api/group/remove-member": self.handle_group_remove_member,
            "/api/group/chat": self.handle_group_chat_post,
            "/api/group/keep": self.handle_group_keep,
            "/api/group/split/create": self.handle_group_split_create,
            "/api/group/split/verify-payment": self.handle_group_split_verify_payment,
            "/api/group/split/confirm-cash": self.handle_group_split_confirm_cash,
            "/api/group/cart": self.handle_update_group_cart,
            "/api/auth/send-otp": self.handle_auth_send_otp,
            "/api/auth/verify-otp": self.handle_auth_verify_otp,
            "/api/auth/oauth": self.handle_auth_oauth,
            "/api/auth/login-password": self.handle_auth_login_password,
            "/api/auth/register-password": self.handle_auth_register_password,
            "/api/auth/reset-password": self.handle_auth_reset_password,
            "/api/auth/logout": self.handle_auth_logout,
            "/api/auth/demo-login": self.handle_auth_demo_login,
            "/api/auth/dev-login": self.handle_auth_dev_login,
            "/api/auth/configure-smtp": self.handle_auth_configure_smtp,
            "/api/staff/login": self.handle_staff_login,
            "/api/owner/staff/add": self.handle_owner_add_staff,
            "/api/owner/staff/remove": self.handle_owner_remove_staff,
            "/api/owner/staff/settings": self.handle_owner_staff_settings,
            "/api/staff/sections/assign": self.handle_staff_assign_sections,
            "/api/staff/status": self.handle_staff_set_status,
            "/api/staff/alert/ack": self.handle_staff_ack_alert,
            "/api/staff/order/status": self.handle_staff_order_status,
            "/api/guest/request": self.handle_guest_request,
            "/api/guest/order": self.handle_guest_order,
        }
        handler = routes.get(parsed.path)
        if handler:
            if parsed.path.startswith(("/api/auth/", "/api/reserve", "/api/payment/", "/api/split/")):
                client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
                if not check_rate_limit(client_ip, bucket=parsed.path, limit=60, window_sec=60):
                    self.send_json_response({"success": False, "error": "RATE_LIMITED: Too many requests. Please wait a minute."}, status=429)
                    return
            handler()
        else:
            self.send_json_response({"success": False, "error": "Endpoint not found"}, status=404)

    def handle_serve_html(self, filename):
        file_path = os.path.join(PUBLIC_DIR, filename)
        try:
            with open(file_path, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)
        except Exception as e:
            self.send_error(500, f"Error reading {filename}: {e}")

    def handle_serve_index(self):
        self.handle_serve_html("index.html")

    def handle_serve_auth(self):
        self.handle_serve_html("auth.html")

    def handle_get_locations(self):
        self.send_json_response({"success": True, "locations": DEHRADUN_HUBS})

    def handle_get_venues(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        budget_paise = int(params.get("budget", [14000])[0]) # Default ₹140
        locality = params.get("locality", [None])[0]

        # Resolve locality coordinates if specified
        user_lat = 30.3165 # Default Clock Tower
        user_lng = 78.0322
        if locality:
            matched_hub = next((h for h in DEHRADUN_HUBS if h["id"] == locality), None)
            if matched_hub:
                user_lat = matched_hub["lat"]
                user_lng = matched_hub["lng"]

        # Override with explicit lat/lng if provided (e.g. from live GPS)
        if params.get("lat") and params.get("lng"):
            try:
                user_lat = float(params.get("lat")[0])
                user_lng = float(params.get("lng")[0])
            except ValueError:
                pass

        vibe_filter = params.get("vibe", [None])[0]
        def _csv_set(key):
            raw = params.get(key, [""])[0]
            return {x.strip().lower() for x in raw.split(",") if x.strip()}

        req_views = _csv_set("views")
        req_ambience = _csv_set("ambience")
        req_seating = _csv_set("seating")
        req_occasions = _csv_set("occasions")
        req_types = _csv_set("venueTypes")
        veg_only = params.get("vegOnly", ["false"])[0].lower() == "true"
        excl_allergens = _csv_set("excludeAllergens")

        data = load_data()
        results = []

        for venue in data["venues"]:
            # Hard Budget Invariant: Minimum spend must be <= budget
            if venue["minSpendPaise"] > budget_paise:
                continue

            # Optional Vibe Filter
            if vibe_filter and vibe_filter not in venue.get("vibeTags", []):
                continue

            # Multi-Select Experience Filters
            v_views = {x.lower() for x in venue.get("views", [])} | {x.lower() for x in venue.get("vibeTags", [])}
            v_amb = {x.lower() for x in venue.get("ambience", [])} | {x.lower() for x in venue.get("vibeTags", [])}
            v_seat = {x.lower() for x in venue.get("seatingTypes", [])} | {x.lower() for x in venue.get("vibeTags", [])}
            v_occ = {x.lower() for x in venue.get("occasions", [])}
            v_type = str(venue.get("venueType", "Cafe")).lower()

            if req_views and not req_views.issubset(v_views):
                continue
            if req_ambience and not req_ambience.issubset(v_amb):
                continue
            if req_seating and not req_seating.issubset(v_seat):
                continue
            if req_occasions and not req_occasions.issubset(v_occ):
                continue
            if req_types and v_type not in req_types:
                continue

            # Dietary, Allergy & Item Availability Filtering BEFORE Knapsack
            eligible_menu = []
            for m in venue.get("menu", []):
                if not m.get("isAvailable", True):
                    continue
                if veg_only and not m.get("isVeg", True):
                    continue
                m_allergens = {str(a).lower() for a in m.get("allergens", [])}
                if excl_allergens and (excl_allergens & m_allergens):
                    continue
                eligible_menu.append(m)

            # Calculate exact distance
            dist_km = haversine_distance_km(user_lat, user_lng, venue["latitude"], venue["longitude"])

            # Tax-aware budget invariant: ensure combo or at least one eligible menu item fits budget_paise
            tax_inclusive = bool(venue.get("taxInclusive", True))
            gst_pct = 0 if tax_inclusive else int(venue.get("gstPercent", 5))
            effective_menu_budget = budget_paise if gst_pct == 0 else int(budget_paise * 100 / (100 + gst_pct))

            affordable_items = [
                m for m in eligible_menu
                if (m["pricePaise"] + (0 if tax_inclusive else math.ceil(m["pricePaise"] * gst_pct / 100))) <= budget_paise
            ]
            if not affordable_items:
                continue # No eligible menu item fits within budget

            # Run Knapsack Optimizer on eligible menu items only
            combo = solve_knapsack_combo(eligible_menu, effective_menu_budget)
            if combo:
                gst_paise = 0 if tax_inclusive else math.ceil(combo["totalCostPaise"] * gst_pct / 100)
                tax_incl_total = combo["totalCostPaise"] + gst_paise
                if tax_incl_total <= budget_paise:
                    combo["gstPaise"] = gst_paise
                    combo["finalTaxInclusivePaise"] = tax_incl_total
                else:
                    combo = None

            if combo:
                remaining_paise = max(0, budget_paise - combo["finalTaxInclusivePaise"])
            else:
                min_item_paise = min(
                    m["pricePaise"] + (0 if tax_inclusive else math.ceil(m["pricePaise"] * gst_pct / 100))
                    for m in affordable_items
                )
                remaining_paise = max(0, budget_paise - min_item_paise)

            item = dict(venue)
            item["taxInclusive"] = tax_inclusive
            item["gstPercent"] = gst_pct
            item["optimalCombo"] = combo
            item["menu"] = enrich_menu_placeholders(item.get("menu", []))
            item["showPlaceholderPhotos"] = SHOW_PLACEHOLDER_PHOTOS
            item["remainingBudgetPaise"] = remaining_paise
            item["filteredMenu"] = eligible_menu
            if item.get("kycStatus") == "rejected":
                continue
            # Strip sensitive owner/KYC/bank fields from public student endpoint
            item.pop("ownerSecret", None)
            item.pop("kycDetails", None)
            item.pop("payoutDetails", None)
            item.pop("termsAccepted", None)

            # Live Crowd / Seat Meter
            now_ts = time.time()
            total_tables = int(item.get("tableConfig", {}).get("totalTables", 8))
            occupied_tables = len([
                r for r in data.get("reservations", [])
                if r.get("venueId") == item["id"]
                and (
                    r.get("status") == "seated"
                    or (
                        r.get("status") in ("held", "confirmed", "paid_confirmed")
                        and r.get("expiresAt", 0) > now_ts
                        and r.get("scheduledAt", now_ts) <= now_ts + 2700
                    )
                )
            ])
            free_tables = max(0, total_tables - occupied_tables)
            item["liveAvailability"] = {
                "freeTables": free_tables,
                "totalTables": total_tables,
                "occupiedTables": occupied_tables,
                "status": "packed" if free_tables == 0 else ("filling" if free_tables <= 2 else "available")
            }

            # Effective Discount (including Off-Peak Happy Hour)
            eff_disc = get_effective_discount(item)
            item["effectiveDiscount"] = eff_disc

            # Verified Diner Reviews
            reviews = item.get("reviews", [])
            item["reviewsCount"] = len(reviews)
            if reviews:
                item["verifiedRating"] = round(sum(r.get("rating", 5) for r in reviews) / len(reviews), 1)
            else:
                item["verifiedRating"] = item.get("rating", 4.6)
            item["distanceKm"] = dist_km
            item["optimalCombo"] = combo
            item["menu"] = enrich_menu_placeholders(item.get("menu", []))
            item["showPlaceholderPhotos"] = SHOW_PLACEHOLDER_PHOTOS
            
            # Dynamically generate budget-adaptive combos (2, 3, 4 items scaled to budget + printed at last)
            item["combos"] = generate_cafe_combos(venue.get("menu", []), venue.get("printedCombos", []), budget_paise)
            
            results.append(item)

        # Sort by distance (or ML semantic match if search query `q` is provided)
        search_q = (params.get("q", [""])[0] or "").strip()
        if search_q:
            results = ml_engine.smart_search_venues(search_q, results)
        else:
            results.sort(key=lambda x: x["distanceKm"])

        self.send_json_response({"success": True, "count": len(results), "venues": results})

    def handle_ml_recommend_addons(self):
        body = self.read_json()
        venue_id = body.get("venueId")
        items = body.get("items", [])
        limit = int(body.get("limit", 3))

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        recs = ml_engine.recommend_cart_addons(items, venue.get("menu", []), limit=limit)
        self.send_json_response({"success": True, "venueId": venue_id, "recommendations": recs})

    def handle_parse_menu(self):
        body = self.read_json()
        file_name = body.get("fileName", "menu_card.pdf")
        file_type = body.get("fileType", "pdf")
        file_data = body.get("fileData", "")

        result = parse_menu_document(file_name, file_type, file_data)
        self.send_json_response(result)

    def handle_dev_audit_logs(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        if not self.require_dev(params):
            return
        data = load_data()
        limit = min(100, int(params.get("limit", [50])[0]))
        self.send_json_response({"success": True, "logs": data.get("auditLogs", [])[:limit]})

    def handle_dev_ml_status(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        if not self.require_dev(params):
            return
        _, meta = ml_engine.get_dish_model()
        self.send_json_response({"success": True, "engine": "DineDynamic Personal ML (RapidOCR + TF-IDF)", "meta": meta})

    def handle_dev_ml_retrain(self):
        body = self.read_json()
        if not self.require_dev(body):
            return
        meta = ml_engine.train_and_save_model()
        self.send_json_response({"success": True, "message": "Personal ML model retrained!", "meta": meta})

    def handle_get_owner_earnings(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth

        data = load_data()
        venues = data.get("venues", [])
        target_venue = next((v for v in venues if v.get("id") == linked_venue_id), None)

        reservations = data.get("reservations", [])
        payments = data.get("payments", [])
        if not is_dev:
            reservations = [r for r in reservations if r.get("venueId") == linked_venue_id]
            payments = [p for p in payments if p.get("venueId") == linked_venue_id]

        gross_food_paise = 0
        discount_funded_paise = 0
        platform_fee_paise = 0
        forfeited_noshow_paise = 0
        paid_orders_count = 0

        for p in payments:
            if p.get("status") in ("paid", "captured", "settled"):
                gross_food_paise += int(p.get("billPaise") or p.get("itemSubtotalPaise") or 0)
                discount_funded_paise += int(p.get("discountPaise") or 0)
                platform_fee_paise += int(p.get("platformFeePaise") or 2000)
                paid_orders_count += 1

        for r in reservations:
            if r.get("refundStatus") == "forfeited_to_cafe":
                forfeited_noshow_paise += int(r.get("depositPaise") or r.get("paidPaise") or 0)

        net_cafe_earnings_paise = max(0, gross_food_paise - discount_funded_paise) + forfeited_noshow_paise
        payout_info = {}
        if target_venue and target_venue.get("payoutDetails"):
            pd = target_venue["payoutDetails"]
            payout_info = {
                "accountHolder": pd.get("accountHolder", ""),
                "accountNumberMasked": pd.get("accountNumberMasked", "XXXX"),
                "ifscCode": pd.get("ifscCode", ""),
                "upiId": pd.get("upiId", "")
            }

        self.send_json_response({
            "success": True,
            "venueId": linked_venue_id,
            "venueName": target_venue.get("name") if target_venue else "All Venues (Developer)",
            "paidOrdersCount": paid_orders_count,
            "totalReservations": len(reservations),
            "grossFoodPaise": gross_food_paise,
            "discountFundedPaise": discount_funded_paise,
            "platformFeePaise": platform_fee_paise,
            "forfeitedNoShowPaise": forfeited_noshow_paise,
            "netCafeEarningsPaise": net_cafe_earnings_paise,
            "payoutAccount": payout_info
        })

    def handle_get_owner_menu(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue and is_dev:
            venue = data.get("venues", [None])[0]
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        self.send_json_response({
            "success": True,
            "venueId": venue["id"],
            "venueName": venue["name"],
            "defaultPrepMinutes": venue.get("defaultPrepMinutes", 15),
            "menu": venue.get("menu", []),
            "reviews": venue.get("reviews", [])
        })

    def handle_owner_menu_toggle(self):
        body = self.read_json()
        dish_name = str(body.get("dishName") or "").strip()
        is_available = bool(body.get("isAvailable", True))
        new_price_paise = body.get("pricePaise")
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        item = next((m for m in venue.get("menu", []) if m.get("name", "").lower() == dish_name.lower()), None)
        if not item:
            self.send_json_response({"success": False, "error": "DISH_NOT_FOUND"}, status=404)
            return
        item["isAvailable"] = is_available
        if new_price_paise is not None and int(new_price_paise) > 0:
            item["pricePaise"] = int(new_price_paise)
        save_data(data)
        self.send_json_response({"success": True, "item": item})

    def handle_owner_prep_time(self):
        body = self.read_json()
        mins = max(5, min(90, int(body.get("defaultPrepMinutes", 15))))
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        venue["defaultPrepMinutes"] = mins
        save_data(data)
        self.send_json_response({"success": True, "defaultPrepMinutes": mins})

    def handle_get_owner_tables(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue and is_dev:
            venue = data.get("venues", [None])[0]
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        tables = get_venue_tables(venue)
        res_list = [r for r in data.get("reservations", []) if r.get("venueId") == venue["id"] and r.get("status") in ("held", "confirmed", "paid_confirmed", "seated")]
        self.send_json_response({
            "success": True,
            "venueId": venue["id"],
            "venueName": venue["name"],
            "tables": tables,
            "seatingCategories": SEATING_CATEGORIES,
            "calendarReservations": sorted(res_list, key=lambda x: x.get("scheduledAt", x.get("createdAt", 0)))
        })

    def handle_owner_tables_save(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        data = load_data()
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        raw_tables = body.get("tables") or []
        cleaned = []
        cats = []
        for idx, t in enumerate(raw_tables, start=1):
            cap = max(1, min(20, int(t.get("capacity", 4))))
            cat = str(t.get("seatingCategory") or "Centre").strip()
            if cat not in SEATING_CATEGORIES:
                cat = _SEATING_MAP.get(cat.lower(), "Centre")
            if cat not in cats:
                cats.append(cat)
            t_num = int(t.get("tableNum") or idx)
            t_id = str(t.get("tableId") or f"T-{t_num:02d}").strip()
            cleaned.append({
                "tableId": t_id,
                "tableNum": t_num,
                "capacity": cap,
                "seatingCategory": cat,
                "isBlocked": bool(t.get("isBlocked", False))
            })
        if not cleaned:
            self.send_json_response({"success": False, "error": "EMPTY_TABLES: Add at least 1 table."}, status=400)
            return
        venue["tables"] = cleaned
        venue["seatingTypes"] = cats
        venue["tableConfig"] = {
            "twoSeaters": sum(1 for t in cleaned if t["capacity"] <= 2),
            "fourSeaters": sum(1 for t in cleaned if 3 <= t["capacity"] <= 4),
            "sixSeaters": sum(1 for t in cleaned if t["capacity"] >= 5),
            "totalTables": len(cleaned),
            "totalSeats": sum(t["capacity"] for t in cleaned)
        }
        save_data(data)
        self.send_json_response({"success": True, "tables": cleaned, "tableConfig": venue["tableConfig"]})

    def handle_owner_table_toggle_block(self):
        body = self.read_json()
        table_id = str(body.get("tableId") or "").strip()
        is_blocked = bool(body.get("isBlocked", True))
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        data = load_data()
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        tables = get_venue_tables(venue)
        tbl = next((t for t in tables if t["tableId"] == table_id), None)
        if not tbl:
            self.send_json_response({"success": False, "error": "TABLE_NOT_FOUND"}, status=404)
            return
        tbl["isBlocked"] = is_blocked
        venue["tables"] = tables
        save_data(data)
        self.send_json_response({"success": True, "table": tbl})

    def handle_booking_availability(self, parsed):
        from datetime import datetime, timedelta, timezone
        IST = timezone(timedelta(hours=5, minutes=30))
        today_ist = datetime.now(IST).strftime("%Y-%m-%d")
        params = urllib.parse.parse_qs(parsed.query)
        venue_id = params.get("venueId", [""])[0].strip()
        date_str = params.get("date", [today_ist])[0].strip()
        if date_str < today_ist:
            self.send_json_response({"success": False, "error": "PAST_DATE: Past dates cannot be booked.", "slots": []}, status=400)
            return
        party_size = max(1, int(params.get("partySize", [2])[0]))
        duration_minutes = max(30, min(240, int(params.get("durationMinutes", [60])[0])))

        data = load_data()
        now = time.time()
        expire_stale_holds(data.get("reservations", []), now)
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        tables = get_venue_tables(venue)
        eligible_tables = [t for t in tables if not t.get("isBlocked") and t.get("capacity", 2) >= party_size]
        open_str = venue.get("openTime", "09:00")
        close_str = venue.get("closeTime", "23:00")
        try:
            oh, om = [int(x) for x in open_str.split(":")]
            ch, cm = [int(x) for x in close_str.split(":")]
        except Exception:
            oh, om, ch, cm = 9, 0, 23, 0

        open_mins = oh * 60 + om
        close_mins = ch * 60 + cm
        if close_mins <= open_mins:
            close_mins = 23 * 60

        slots = []
        for cur in range(open_mins, close_mins - 30 + 1, 30):
            hh, mm = divmod(cur, 60)
            t_str = f"{hh:02d}:{mm:02d}"
            try:
                slot_dt = datetime.strptime(f"{date_str} {t_str}", "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                slot_ts = slot_dt.timestamp()
            except ValueError:
                continue
            if slot_ts < now - 300:
                continue
            overlaps = get_overlapping_reservations(data.get("reservations", []), venue_id, slot_ts, duration_minutes, now)
            occ_ids = {r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}" for r in overlaps}
            free = [t for t in eligible_tables if t["tableId"] not in occ_ids]
            slot_disc = get_effective_discount(venue, slot_dt)
            slots.append({
                "time": t_str,
                "label": slot_dt.strftime("%I:%M %p").lstrip("0"),
                "availableCount": len(free),
                "isAvailable": len(free) > 0,
                "isHappyHour": bool(slot_disc.get("isHappyHour")),
                "discountPercent": int(slot_disc.get("discountPercent", 0)) if slot_disc.get("enabled") else 0
            })

        cats = sorted(list({t["seatingCategory"] for t in tables if not t.get("isBlocked")}))
        self.send_json_response({
            "success": True,
            "venueId": venue_id,
            "date": date_str,
            "openTime": open_str,
            "closeTime": close_str,
            "seatingCategories": cats,
            "slots": slots
        })

    def handle_booking_table_map(self, parsed):
        from datetime import datetime
        params = urllib.parse.parse_qs(parsed.query)
        venue_id = params.get("venueId", [""])[0].strip()
        date_str = params.get("date", [datetime.now().strftime("%Y-%m-%d")])[0].strip()
        time_str = params.get("time", [""])[0].strip()
        party_size = max(1, int(params.get("partySize", [2])[0]))
        duration_minutes = max(30, min(240, int(params.get("durationMinutes", [60])[0])))
        pref_cat = params.get("seatingCategory", [""])[0].strip()

        data = load_data()
        now = time.time()
        expire_stale_holds(data.get("reservations", []), now)
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        slot_ts = now
        if date_str and time_str:
            try:
                slot_ts = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M").timestamp()
            except ValueError:
                pass

        overlaps = get_overlapping_reservations(data.get("reservations", []), venue_id, slot_ts, duration_minutes, now)
        occ_by_id = {(r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}"): r for r in overlaps}

        tables = get_venue_tables(venue)
        mapped = []
        avail_cats = set()
        for t in tables:
            tid = t["tableId"]
            occ = occ_by_id.get(tid)
            if t.get("isBlocked"):
                st = "blocked"
            elif occ:
                st = "held" if occ.get("status") == "held" else "booked"
            elif t.get("capacity", 2) < party_size:
                st = "too_small"
            else:
                st = "available"
                avail_cats.add(t["seatingCategory"])
            mapped.append({
                **t,
                "status": st,
                "holdExpiresAt": occ.get("expiresAt") if occ and occ.get("status") == "held" else None
            })

        pref_available = True
        alternatives = []
        if pref_cat and pref_cat != "Any Available":
            pref_available = any(t["status"] == "available" and t["seatingCategory"] == pref_cat for t in mapped)
            if not pref_available:
                alternatives = sorted(list(avail_cats))

        seating_areas = get_venue_seating_areas(
            venue,
            reservations=data.get("reservations", []),
            now=now,
            slot_ts=slot_ts,
            duration_minutes=duration_minutes,
            party_size=party_size
        )

        self.send_json_response({
            "success": True,
            "venueId": venue_id,
            "tables": mapped,
            "seatingAreas": seating_areas,
            "preferredAvailable": pref_available,
            "alternatives": alternatives
        })

    def handle_get_seating_areas(self, parsed):
        from datetime import datetime
        params = urllib.parse.parse_qs(parsed.query)
        venue_id = params.get("venueId", [""])[0].strip()
        date_str = params.get("date", [""])[0].strip()
        time_str = params.get("time", [""])[0].strip()
        party_size = max(1, int(params.get("partySize", [1])[0]))
        duration_minutes = max(30, min(240, int(params.get("durationMinutes", [60])[0])))

        data = load_data()
        now = time.time()
        expire_stale_holds(data.get("reservations", []), now)
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        slot_ts = now
        if date_str and time_str:
            try:
                slot_ts = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M").timestamp()
            except ValueError:
                pass

        areas = get_venue_seating_areas(
            venue,
            reservations=data.get("reservations", []),
            now=now,
            slot_ts=slot_ts,
            duration_minutes=duration_minutes,
            party_size=party_size
        )
        self.send_json_response({
            "success": True,
            "venueId": venue_id,
            "venueName": venue.get("name"),
            "seatingAreas": areas
        })

    def handle_get_owner_seating_areas(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        target_id = params.get("venueId", [""])[0].strip() if is_dev else venue_id
        if not target_id:
            target_id = venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        areas = get_venue_seating_areas(venue, reservations=data.get("reservations", []), now=time.time())
        tables = get_venue_tables(venue)
        self.send_json_response({
            "success": True,
            "venueId": target_id,
            "categories": SEATING_CATEGORIES,
            "displayLabels": SEATING_AREA_DISPLAY_LABELS,
            "seatingAreas": areas,
            "tables": tables
        })

    def handle_owner_seating_area_save(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        raw_cat = str(body.get("category") or "").strip()
        cat = _SEATING_MAP.get(raw_cat.lower(), raw_cat)
        if cat not in SEATING_CATEGORIES:
            self.send_json_response({"success": False, "error": f"INVALID_CATEGORY: {raw_cat}"}, status=400)
            return

        area_name = str(body.get("areaName") or SEATING_AREA_DISPLAY_LABELS.get(cat, cat)).strip()[:80]
        description = str(body.get("description") or "").strip()[:400]
        capacity_range = str(body.get("capacityRange") or "").strip()[:40]
        is_available = bool(body.get("isAvailable", True))
        is_premium = bool(body.get("isPremium", False))
        extra_charge = max(0, int(body.get("extraChargeRupees") or 0))
        req_table_ids = [str(x).strip() for x in (body.get("tableIds") or []) if str(x).strip()]

        tables = get_venue_tables(venue)
        valid_ids = {t["tableId"] for t in tables}
        assigned_ids = [tid for tid in req_table_ids if tid in valid_ids]
        if assigned_ids:
            for t in tables:
                if t["tableId"] in assigned_ids:
                    t["seatingCategory"] = cat
            venue["tables"] = tables
            cats = []
            for t in tables:
                if t["seatingCategory"] not in cats:
                    cats.append(t["seatingCategory"])
            venue["seatingTypes"] = cats

        stored = venue.setdefault("seatingAreas", {})
        existing = stored.get(cat) or {}
        stored[cat] = {
            "id": existing.get("id") or f"sa-{re.sub(r'[^a-z0-9]+', '-', cat.lower()).strip('-')}",
            "category": cat,
            "areaName": area_name,
            "description": description,
            "tableIds": assigned_ids if assigned_ids else [t["tableId"] for t in tables if t["seatingCategory"] == cat],
            "capacityRange": capacity_range,
            "isAvailable": is_available,
            "isPremium": is_premium,
            "extraChargeRupees": extra_charge,
            "verified": bool(existing.get("verified", False)),
            "photos": existing.get("photos") or [],
            "reports": existing.get("reports") or []
        }
        save_data(data)
        areas = get_venue_seating_areas(venue, reservations=data.get("reservations", []), now=time.time())
        self.send_json_response({"success": True, "seatingAreas": areas, "tables": tables})

    def handle_owner_seating_upload_photo(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        raw_cat = str(body.get("category") or "").strip()
        cat = _SEATING_MAP.get(raw_cat.lower(), raw_cat)
        if cat not in SEATING_CATEGORIES:
            self.send_json_response({"success": False, "error": f"INVALID_CATEGORY: {raw_cat}"}, status=400)
            return

        file_name = str(body.get("fileName") or "photo.jpg").strip()
        data_url = body.get("dataUrl") or body.get("fileData") or ""
        caption = str(body.get("caption") or "").strip()[:140]
        make_primary = bool(body.get("isPrimary", False))

        try:
            url_path, byte_len = validate_and_save_seating_photo(target_id, file_name, data_url)
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return

        stored = venue.setdefault("seatingAreas", {})
        area = stored.setdefault(cat, {
            "id": f"sa-{re.sub(r'[^a-z0-9]+', '-', cat.lower()).strip('-')}",
            "category": cat,
            "areaName": SEATING_AREA_DISPLAY_LABELS.get(cat, cat),
            "description": f"Dedicated {SEATING_AREA_DISPLAY_LABELS.get(cat, cat).lower().replace(' seating', '')} seating zone.",
            "tableIds": [t["tableId"] for t in get_venue_tables(venue) if t["seatingCategory"] == cat],
            "capacityRange": "",
            "isAvailable": True,
            "isPremium": False,
            "extraChargeRupees": 0,
            "verified": False,
            "photos": [],
            "reports": []
        })
        photos = area.setdefault("photos", [])
        if make_primary or not photos:
            for p in photos:
                p["isPrimary"] = False
            make_primary = True

        photo_obj = {
            "id": f"ph-{uuid.uuid4().hex[:8]}",
            "url": url_path,
            "fileName": file_name[:80],
            "sizeBytes": byte_len,
            "caption": caption,
            "isPrimary": make_primary,
            "uploadedBy": "owner",
            "verified": bool(area.get("verified", False)),
            "createdAt": int(time.time())
        }
        photos.append(photo_obj)
        save_data(data)
        self.send_json_response({"success": True, "photo": photo_obj, "photos": photos})

    def handle_owner_seating_photo_action(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        raw_cat = str(body.get("category") or "").strip()
        cat = _SEATING_MAP.get(raw_cat.lower(), raw_cat)
        photo_id = str(body.get("photoId") or "").strip()
        action = str(body.get("action") or "").strip()

        area = (venue.get("seatingAreas") or {}).get(cat)
        if not area:
            self.send_json_response({"success": False, "error": "SEATING_AREA_NOT_FOUND"}, status=404)
            return
        photos = area.get("photos") or []
        target_photo = next((p for p in photos if p.get("id") == photo_id), None)
        if not target_photo:
            self.send_json_response({"success": False, "error": "PHOTO_NOT_FOUND"}, status=404)
            return

        if action == "set_primary":
            for p in photos:
                p["isPrimary"] = (p.get("id") == photo_id)
        elif action == "edit_caption":
            target_photo["caption"] = str(body.get("caption") or "").strip()[:140]
        elif action == "delete":
            delete_seating_photo_file(target_photo.get("url"))
            area["photos"] = [p for p in photos if p.get("id") != photo_id]
            if area["photos"] and not any(p.get("isPrimary") for p in area["photos"]):
                area["photos"][0]["isPrimary"] = True
        else:
            self.send_json_response({"success": False, "error": "INVALID_ACTION"}, status=400)
            return

        save_data(data)
        self.send_json_response({"success": True, "photos": area["photos"]})

    def handle_report_seating_photo(self):
        body = self.read_json()
        venue_id = str(body.get("venueId") or "").strip()
        raw_cat = str(body.get("category") or "").strip()
        cat = _SEATING_MAP.get(raw_cat.lower(), raw_cat)
        photo_id = str(body.get("photoId") or "").strip()
        reason = str(body.get("reason") or "Outdated or misleading seating photograph").strip()[:240]

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        area = (venue.get("seatingAreas") or {}).get(cat)
        if not area:
            self.send_json_response({"success": False, "error": "SEATING_AREA_NOT_FOUND"}, status=404)
            return

        reports = area.setdefault("reports", [])
        reports.append({
            "id": f"rep-{uuid.uuid4().hex[:8]}",
            "photoId": photo_id,
            "reason": reason,
            "reportedAt": int(time.time())
        })
        save_data(data)
        self.send_json_response({"success": True, "reportCount": len(reports)})

    def handle_admin_verify_seating_photo(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, _ = auth
        if not is_dev:
            self.send_json_response({"success": False, "error": "ADMIN_ONLY"}, status=403)
            return
        body = self.read_json()
        venue_id = str(body.get("venueId") or "").strip()
        raw_cat = str(body.get("category") or "").strip()
        cat = _SEATING_MAP.get(raw_cat.lower(), raw_cat)
        verified = bool(body.get("verified", True))

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        area = (venue.get("seatingAreas") or {}).get(cat)
        if not area:
            self.send_json_response({"success": False, "error": "SEATING_AREA_NOT_FOUND"}, status=404)
            return
        area["verified"] = verified
        for p in area.get("photos") or []:
            p["verified"] = verified
        save_data(data)
        self.send_json_response({"success": True, "verified": verified})

    def handle_get_passport(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        data = load_data()
        user = next((u for u in data.get("users", []) if u.get("id") == session.get("userId")), None) or {}
        u_name = (user.get("name") or "").strip().lower()
        u_phone = re.sub(r"\D", "", user.get("phone") or "")[-10:]

        # ONLY reward verified 'seated' visits — never cancelled, expired, or rejected!
        verified_visits = []
        for r in data.get("reservations", []):
            if r.get("status") != "seated":
                continue
            r_phone = re.sub(r"\D", "", r.get("phone") or "")[-10:]
            r_name = (r.get("guestName") or "").strip().lower()
            if (u_phone and r_phone == u_phone) or (u_name and r_name == u_name) or r.get("userId") == session.get("userId"):
                verified_visits.append(r)

        venue_ids = [r.get("venueId") for r in verified_visits if r.get("venueId")]
        unique_cafes = sorted(list(set(venue_ids)))
        repeat_visits = max(0, len(venue_ids) - len(unique_cafes))
        combos_tried = sum(1 for r in verified_visits if r.get("orderItems"))

        venues_map = {v["id"]: v for v in data.get("venues", [])}
        experiences = set()
        verified_reviews_count = 0
        for vid in unique_cafes:
            v = venues_map.get(vid, {})
            for tag in v.get("views", []) + v.get("ambience", []):
                experiences.add(tag)
        for v in data.get("venues", []):
            for rv in v.get("reviews", []):
                if rv.get("verifiedDiner") and u_name and (rv.get("guestName", "").strip().lower() == u_name):
                    verified_reviews_count += 1

        reward_points = (len(verified_visits) * 50) + (verified_reviews_count * 20)
        tier = "Connoisseur" if reward_points >= 300 else ("Foodie" if reward_points >= 100 else "Explorer")
        if reward_points < 100:
            next_tier, next_tier_pts, prog_pct = "Foodie", 100, min(100, int((reward_points / 100) * 100))
        elif reward_points < 300:
            next_tier, next_tier_pts, prog_pct = "Connoisseur", 300, min(100, int(((reward_points - 100) / 200) * 100))
        else:
            next_tier, next_tier_pts, prog_pct = None, 300, 100

        from datetime import datetime as _dt_fmt
        payments_by_ref = {}
        for pay in data.get("payments", []):
            ref = pay.get("holdId") or pay.get("reservationId") or pay.get("orderId")
            if ref:
                payments_by_ref[ref] = pay

        stamps_map = {}
        for r in verified_visits:
            vid = r.get("venueId")
            if not vid:
                continue
            v_obj = venues_map.get(vid, {})
            ts = float(r.get("seatedAt") or r.get("scheduledAt") or r.get("createdAt") or time.time())
            date_label = _dt_fmt.fromtimestamp(ts).strftime("%d %b %Y")
            if vid not in stamps_map:
                my_rev = None
                for rv in v_obj.get("reviews", []):
                    if rv.get("verifiedDiner") and u_name and (rv.get("guestName", "").strip().lower() == u_name):
                        my_rev = {
                            "rating": rv.get("rating"),
                            "comment": rv.get("comment") or rv.get("text") or "",
                            "ownerReply": rv.get("ownerReply") or rv.get("reply") or ""
                        }
                        break
                stamps_map[vid] = {
                    "venueId": vid,
                    "venueName": v_obj.get("name") or r.get("venueName") or "Cafe",
                    "hubArea": v_obj.get("hubArea") or "Dehradun",
                    "firstVisitTs": ts,
                    "firstVisitAt": date_label,
                    "visitCount": 0,
                    "visitDates": [],
                    "orders": [],
                    "myReview": my_rev
                }
            st = stamps_map[vid]
            st["visitCount"] += 1
            if ts < st["firstVisitTs"]:
                st["firstVisitTs"] = ts
                st["firstVisitAt"] = date_label
            st["visitDates"].append(date_label)
            pay_rec = payments_by_ref.get(r.get("holdId")) or payments_by_ref.get(r.get("id"))
            order_items = r.get("orderItems") or (pay_rec.get("items") if pay_rec else None) or []
            total_paise = int((pay_rec or {}).get("totalPaidPaise") or (pay_rec or {}).get("finalTotalPaise") or r.get("paidPaise") or 0)
            if order_items or total_paise > 0:
                st["orders"].append({
                    "date": date_label,
                    "items": order_items,
                    "totalPaise": total_paise
                })

        stamps_list = sorted(stamps_map.values(), key=lambda x: x["firstVisitTs"])
        visited_set = set(unique_cafes)
        now_ts = time.time()
        all_res = data.get("reservations", [])
        airports = []
        for v in data.get("venues", []):
            if v.get("isApproved", True) is False:
                continue
            lat = v.get("latitude")
            lng = v.get("longitude")
            if lat is None or lng is None:
                continue
            max_t = int((v.get("tableConfig") or {}).get("totalTables", 8))
            occ = len(get_overlapping_reservations(all_res, v["id"], now_ts, 60, now_ts))
            free_t = max(0, max_t - occ)
            airports.append({
                "id": v["id"],
                "name": v.get("name", ""),
                "latitude": lat,
                "longitude": lng,
                "hubArea": v.get("hubArea", "Dehradun"),
                "rating": v.get("verifiedRating") or round((v.get("billAccuracyScore", 92) / 20), 1),
                "freeTables": free_t,
                "totalTables": max_t,
                "visited": v["id"] in visited_set
            })

        self.send_json_response({
            "success": True,
            "passport": {
                "userName": user.get("name", "DineDynamic Explorer"),
                "tier": tier,
                "nextTier": next_tier,
                "nextTierPoints": next_tier_pts,
                "progressPercent": prog_pct,
                "rewardPoints": reward_points,
                "visitsCount": len(verified_visits),
                "cafesDiscovered": len(unique_cafes),
                "repeatVisits": repeat_visits,
                "combosTried": combos_tried,
                "experiencesCount": len(experiences),
                "experiences": sorted(list(experiences)),
                "verifiedReviews": verified_reviews_count,
                "stamps": stamps_list,
                "airports": airports
            }
        })

    def handle_owner_delete_venue(self):
        body = self.read_json()
        venue_id = body.get("venueId", "").strip()
        owner_secret = body.get("ownerSecret", "").strip()

        if not venue_id or not owner_secret:
            self.send_json_response({"success": False, "error": "MISSING_CREDENTIALS: Both Venue ID and Owner Secret Key are required."}, status=400)
            return

        data = load_data()
        venue_to_remove = None
        for v in data["venues"]:
            if v["id"] == venue_id or v["slug"] == venue_id:
                venue_to_remove = v
                break

        if not venue_to_remove:
            self.send_json_response({"success": False, "error": f"NOT_FOUND: No cafe found matching ID '{venue_id}'."}, status=404)
            return

        # Scoped Authentication Check
        if venue_to_remove.get("ownerSecret") != owner_secret:
            self.send_json_response({
                "success": False,
                "error": "FORBIDDEN: Invalid Owner Secret Key. You may only delete your own cafe."
            }, status=403)
            return

        # Perform deletion
        data["venues"] = [v for v in data["venues"] if v["id"] != venue_to_remove["id"]]
        data["reservations"] = [r for r in data["reservations"] if r.get("venueId") != venue_to_remove["id"]]
        save_data(data)

        self.send_json_response({
            "success": True,
            "message": f"Cafe '{venue_to_remove['name']}' has been permanently deleted from the DineDynamic network."
        })

    def handle_get_dev_venues(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        if not self.require_dev(params):
            return

        data = load_data()
        venues_report = []
        for v in data["venues"]:
            res_count = len([r for r in data["reservations"] if r.get("venueId") == v["id"]])
            venues_report.append({
                "id": v["id"],
                "name": v["name"],
                "hubArea": v["hubArea"],
                "phone": v.get("phone", "N/A"),
                "ownerSecret": v.get("ownerSecret", "NOT_SET"),
                "websiteUrl": v.get("websiteUrl", ""),
                "minSpendPaise": v.get("minSpendPaise", 0),
                "avgSpendPaise": v.get("avgSpendPaise", 0),
                "menuCount": len(v.get("menu", [])),
                "combosCount": len(v.get("combos", [])),
                "hasMenuDoc": bool(v.get("menuDocument")),
                "activeReservations": res_count,
                "kycStatus": v.get("kycStatus", "verified"),
                "tableConfig": v.get("tableConfig", {"totalTables": 8}),
                "kycDetails": v.get("kycDetails", {}),
                "payoutDetails": {k: val for k, val in v.get("payoutDetails", {}).items() if k != "accountNumber"}
            })

        self.send_json_response({
            "success": True,
            "totalVenues": len(venues_report),
            "venues": venues_report
        })

    def handle_dev_approve_venue(self):
        body = self.read_json()
        if not self.require_dev(body):
            return
        venue_id = body.get("venueId", "").strip()
        status = body.get("status", "verified").strip()
        if status not in ("verified", "pending_review", "rejected"):
            self.send_json_response({"success": False, "error": "INVALID_STATUS"}, status=400)
            return

        data = load_data()
        for v in data.get("venues", []):
            if v.get("id") == venue_id:
                v["kycStatus"] = status
                save_data(data)
                self.send_json_response({"success": True, "venueId": venue_id, "kycStatus": status})
                return
        self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)

    def handle_dev_delete_venue(self):
        body = self.read_json()
        dev_key = body.get("devKey", "") or self.headers.get("X-Dev-Key", "")
        venue_id = body.get("venueId", "").strip()

        session = self.get_authenticated_session()
        is_dev = (session and session.get("role") == "dev") or (dev_key == DEV_ADMIN_KEY)

        if not is_dev:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Invalid developer master key."}, status=401)
            return

        data = load_data()
        initial_count = len(data["venues"])
        data["venues"] = [v for v in data["venues"] if v["id"] != venue_id]
        data["reservations"] = [r for r in data["reservations"] if r.get("venueId") != venue_id]

        if len(data["venues"]) == initial_count:
            self.send_json_response({"success": False, "error": f"NOT_FOUND: Venue '{venue_id}' not found."}, status=404)
            return

        save_data(data)
        self.send_json_response({"success": True, "message": f"Venue '{venue_id}' permanently deleted by Developer."})

    def handle_dev_reset_catalog(self):
        body = self.read_json()
        dev_key = body.get("devKey", "") or self.headers.get("X-Dev-Key", "")

        session = self.get_authenticated_session()
        is_dev = (session and session.get("role") == "dev") or (dev_key == DEV_ADMIN_KEY)

        if not is_dev:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Invalid developer master key."}, status=401)
            return

        store = {"venues": INITIAL_VENUES, "reservations": [], "payments": [], "users": [], "sessions": {}, "otps": {}}
        save_data(store)
        self.send_json_response({"success": True, "message": "Catalog reset to 3 pristine Dehradun anchor cafes."})

    def handle_reserve_table(self):
        body = self.read_json()
        idem_key = (self.headers.get("Idempotency-Key") or body.get("idempotencyKey") or "").strip()
        with db.atomic_lock():
            self._execute_reserve_table(body, idem_key)

    def _execute_reserve_table(self, body, idem_key):
        venue_id = body.get("venueId")
        guest_name = body.get("guestName", "DineDynamic Guest")
        phone = body.get("phone", "")
        time_slot = body.get("timeSlot", "Immediate (Arriving in 15 mins)")
        seating_pref = body.get("seatingPref", "Any Available")
        party_size = int(body.get("partySize", 2))
        party_type = body.get("partyType", "Couple")
        booking_source = str(body.get("bookingSource") or "marketplace").strip()[:40]

        slot_mode = str(body.get("slotMode") or "now").strip().lower()
        scheduled_date = str(body.get("scheduledDate") or "").strip()
        scheduled_time = str(body.get("scheduledTime") or "").strip()
        duration_minutes = max(30, min(240, int(body.get("durationMinutes", 60))))
        special_requests = str(body.get("specialRequests") or "").strip()
        group_id = body.get("groupId")

        data = load_data()
        if idem_key and idem_key in data.get("idempotency", {}):
            self.send_json_response(data["idempotency"][idem_key])
            return
        now = time.time()
        hold_ttl_seconds = 900 # 15 minutes live hold

        scheduled_at = now
        if slot_mode == "scheduled" and scheduled_date and scheduled_time:
            try:
                from datetime import datetime, timedelta, timezone
                IST = timezone(timedelta(hours=5, minutes=30))
                today_ist = datetime.now(IST).strftime("%Y-%m-%d")
                if scheduled_date < today_ist:
                    self.send_json_response({"success": False, "error": "PAST_SLOT: Past dates cannot be booked."}, status=400)
                    return
                dt = datetime.strptime(f"{scheduled_date} {scheduled_time}", "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                scheduled_at = dt.timestamp()
                if scheduled_at < now - 300:
                    self.send_json_response({"success": False, "error": "PAST_SLOT: Please choose a future date and time slot."}, status=400)
                    return
                time_slot = f"Scheduled: {dt.strftime('%d %b %Y, %I:%M %p')}"
            except ValueError:
                self.send_json_response({"success": False, "error": "INVALID_SLOT: Use YYYY-MM-DD and HH:MM."}, status=400)
                return

        # Mark expired holds
        expire_stale_holds(data.get("reservations", []), now)

        target_venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        max_tables = int((target_venue or {}).get("tableConfig", {}).get("totalTables", 8))

        # Check overlapping time-window collisions using durationMinutes
        req_start = scheduled_at
        req_end = scheduled_at + (duration_minutes * 60)
        hold_minutes = body.get("holdMinutes")
        req_table_id = str(body.get("tableId") or "").strip()
        alt_seating = str(body.get("alternativeSeating") or "").strip()
        norm_alt = _SEATING_MAP.get(alt_seating.lower(), alt_seating) if alt_seating else ""
        active_holds = get_overlapping_reservations(data.get("reservations", []), venue_id, scheduled_at, duration_minutes, now)
        occ_ids = {r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}" for r in active_holds}

        venue_tables = get_venue_tables(target_venue) if target_venue else []
        chosen_table = None
        seating_status = "requested"
        if venue_tables:
            eligible = [
                t for t in venue_tables
                if not t.get("isBlocked") and t.get("capacity", 2) >= party_size and t["tableId"] not in occ_ids
            ]
            if req_table_id:
                chosen_table = next((t for t in eligible if t["tableId"] == req_table_id), None)
                if not chosen_table:
                    self.send_json_response({
                        "success": False,
                        "error": f"TABLE_UNAVAILABLE: Table {req_table_id} is occupied, blocked, or too small for {party_size} guests."
                    }, status=409)
                    return
                seating_status = "confirmed_table"
            elif seating_pref and seating_pref != "Any Available":
                norm_pref = _SEATING_MAP.get(seating_pref.lower(), seating_pref)
                chosen_table = next((t for t in eligible if t["seatingCategory"].lower() == norm_pref.lower()), None)
                if chosen_table:
                    seating_status = "requested"
                elif norm_alt and norm_alt in SEATING_CATEGORIES:
                    chosen_table = next((t for t in eligible if t["seatingCategory"].lower() == norm_alt.lower()), None)
                    if chosen_table:
                        seating_status = "alternative"
                if not chosen_table and norm_pref in SEATING_CATEGORIES:
                    alts = sorted(list({t["seatingCategory"] for t in eligible}))
                    self.send_json_response({
                        "success": False,
                        "error": f"SEATING_UNAVAILABLE: No {norm_pref} tables free for {party_size} guests.",
                        "alternatives": alts
                    }, status=409)
                    return
            if not chosen_table and eligible:
                chosen_table = eligible[0]

        if len(active_holds) >= max_tables or (venue_tables and not chosen_table):
            self.send_json_response({
                "success": False,
                "error": f"ALL_TABLES_HELD: All {max_tables} tables currently occupied or on hold. Please retry in 10 minutes."
            }, status=409)
            return

        if chosen_table:
            table_id = chosen_table["tableId"]
            table_num = int(chosen_table["tableNum"])
            seating_cat = chosen_table["seatingCategory"]
            table_name = f"Table {table_id} ({seating_cat})"
        else:
            table_num, table_name = assign_table(active_holds, party_size)
            table_id = f"T-{table_num:02d}"
            seating_cat = seating_pref

        hold_id = str(uuid.uuid4())[:8]
        check_in_otp = str(secrets.randbelow(9000) + 1000)
        effective_expires = (now + int(hold_minutes) * 60) if hold_minutes else (scheduled_at + hold_ttl_seconds)

        venue_name = target_venue["name"] if target_venue else "Dehradun Cafe"
        area_meta = ((target_venue or {}).get("seatingAreas") or {}).get(seating_cat) or {}
        seating_charge_rupees = int(area_meta.get("extraChargeRupees") or 0)

        # P1 Deposit Tiers + Guest Reliability (adjusts against final bill)
        from datetime import datetime as _dt_mod
        slot_dt = _dt_mod.fromtimestamp(scheduled_at)
        is_peak = (19 <= slot_dt.hour <= 21) or (slot_dt.weekday() >= 4)
        base_dep = 0 if party_size <= 2 else (20000 if party_size <= 5 else 50000)
        peak_dep = 10000 if is_peak else 0
        prior_noshows = sum(
            1 for r in data.get("reservations", [])
            if phone and r.get("phone") == phone and r.get("status") == "no_show"
        )
        reliability_dep = min(prior_noshows, 3) * 20000
        deposit_req_paise = base_dep + peak_dep + reliability_dep
        if prior_noshows > 0:
            deposit_tier_label = f"Reliability Guard ({prior_noshows} prior no-show)"
        elif deposit_req_paise == 0:
            deposit_tier_label = "Zero-Deposit Off-Peak"
        else:
            deposit_tier_label = f"{'Peak ' if is_peak else ''}Group Deposit ({party_size}p)"

        reservation = {
            "id": str(uuid.uuid4()),
            "venueId": venue_id,
            "venueName": venue_name,
            "guestName": guest_name,
            "phone": phone,
            "partySize": party_size,
            "partyType": party_type,
            "slotMode": slot_mode,
            "scheduledAt": scheduled_at,
            "durationMinutes": duration_minutes,
            "specialRequests": special_requests,
            "groupId": group_id,
            "timeSlot": time_slot,
            "seatingPref": seating_cat,
            "requestedSeating": seating_pref,
            "alternativeSeating": alt_seating,
            "seatingStatus": seating_status,
            "seatingChargeRupees": seating_charge_rupees,
            "tableId": table_id,
            "tableNum": table_num,
            "tableName": table_name,
            "holdId": hold_id,
            "checkInOtp": check_in_otp,
            "status": "held",
            "paymentStatus": "pending",
            "createdAt": now,
            "expiresAt": effective_expires,
            "bookingSource": booking_source,
            "platformFeePaise": 0 if booking_source == "direct_link" else 2000,
            "depositRequiredPaise": deposit_req_paise,
            "depositTierLabel": deposit_tier_label,
            "depositAdjustsToBill": True
        }

        if "reservations" not in data:
            data["reservations"] = []
        data["reservations"].append(reservation)
        mins_label = int(hold_minutes) if hold_minutes else 15
        resp_payload = {
            "success": True,
            "reservation": reservation,
            "holdId": hold_id,
            "checkInOtp": check_in_otp,
            "tableId": table_id,
            "tableName": table_name,
            "expiresAt": reservation["expiresAt"],
            "message": f"Your table {table_id} ({seating_cat}) is being held for {mins_label} minutes! OTP: {check_in_otp}."
        }
        if idem_key:
            data.setdefault("idempotency", {})[idem_key] = resp_payload
        log_audit_event(data, "TABLE_HOLD_CREATED", "guest", phone or guest_name, reservation["id"], {"venueId": venue_id, "tableId": table_id})
        save_data(data)

        self.send_json_response(resp_payload)

    def handle_confirm_reservation(self):
        body = self.read_json()
        res_id = str(body.get("reservationId") or body.get("holdId") or "").strip()
        if not res_id:
            self.send_json_response({"success": False, "error": "MISSING_RESERVATION_ID"}, status=400)
            return

        with db.atomic_lock():
            data = load_data()
            now = time.time()
            expire_stale_holds(data.get("reservations", []), now)
            target = next((r for r in data.get("reservations", []) if r.get("id") == res_id or r.get("holdId") == res_id), None)
            if not target:
                self.send_json_response({"success": False, "error": "RESERVATION_NOT_FOUND"}, status=404)
                return
            if target.get("status") == "expired":
                save_data(data)
                self.send_json_response({"success": False, "error": "HOLD_EXPIRED: Your table hold expired. Please select a table again."}, status=410)
                return
            if target.get("status") == "confirmed":
                self.send_json_response({"success": True, "reservation": target, "alreadyConfirmed": True})
                return

            target["status"] = "confirmed"
            target["confirmedAt"] = now
            sched_at = target.get("scheduledAt", now)
            dur = int(target.get("durationMinutes", 60)) * 60
            target["expiresAt"] = max(sched_at + dur, now + dur)
            log_audit_event(data, "BOOKING_CONFIRMED", "guest", target.get("guestName"), target["id"], {"tableId": target.get("tableId")})
            save_data(data)
            self.send_json_response({"success": True, "reservation": target, "message": "Booking confirmed!"})

    def handle_owner_register(self):
        body = self.read_json()
        session = self.get_authenticated_session()

        name = body.get("name", "New Cafe").strip()
        address = body.get("address", "").strip()
        hub_area = body.get("hubArea", "Rajpur Road")
        website_url = body.get("websiteUrl", "").strip()
        min_spend_paise = int(body.get("minSpendPaise", 8000))
        avg_spend_paise = int(body.get("avgSpendPaise", 14000))
        vibe_tags = body.get("vibeTags", ["Student Budget", "Quiet Study"])
        menu_document = body.get("menuDocument", None)
        printed_combos = body.get("printedCombos", [])

        # --- 1. Legal & Food Safety KYC (District / Dineout Standard) ---
        kyc = body.get("kycDetails") or {}
        fssai_number = str(kyc.get("fssaiNumber") or body.get("fssaiNumber") or "").strip()
        pan_number = str(kyc.get("panNumber") or body.get("panNumber") or "").strip().upper()
        gstin = str(kyc.get("gstin") or body.get("gstin") or "").strip().upper()
        business_type = str(kyc.get("businessType") or body.get("businessType") or "Sole Proprietorship").strip()
        owner_email = str(kyc.get("ownerEmail") or body.get("ownerEmail") or "").strip()

        if not re.fullmatch(r"\d{14}", fssai_number):
            self.send_json_response({"success": False, "error": "INVALID_FSSAI: Please enter a valid 14-digit FSSAI license/registration number."}, status=400)
            return
        if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan_number):
            self.send_json_response({"success": False, "error": "INVALID_PAN: Please enter a valid 10-character PAN (e.g. ABCDE1234F)."}, status=400)
            return
        if gstin and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gstin):
            self.send_json_response({"success": False, "error": "INVALID_GSTIN: GSTIN must be 15 characters (or leave blank if exempt)."}, status=400)
            return

        # --- 2. Bank / Payout Settlement Details (to receive diner pre-order payouts) ---
        payout = body.get("payoutDetails") or {}
        bank_holder = str(payout.get("accountHolder") or body.get("bankAccountHolder") or "").strip()
        bank_account = str(payout.get("accountNumber") or body.get("bankAccountNumber") or "").strip()
        ifsc_code = str(payout.get("ifscCode") or body.get("ifscCode") or "").strip().upper()
        upi_id = str(payout.get("upiId") or body.get("upiId") or "").strip()

        if not bank_holder or not bank_account or not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc_code):
            self.send_json_response({"success": False, "error": "INVALID_BANK_DETAILS: Account holder name, account number, and valid 11-char IFSC code (e.g. HDFC0001234) are required for payouts."}, status=400)
            return

        # --- 3. Operating Hours & Custom Table Inventory ---
        open_time = str(body.get("openTime") or "09:00").strip()
        close_time = str(body.get("closeTime") or "23:00").strip()
        tbl_in = body.get("tableConfig") or {}
        two_seaters = max(0, int(tbl_in.get("twoSeaters", 3)))
        four_seaters = max(0, int(tbl_in.get("fourSeaters", 3)))
        six_seaters = max(0, int(tbl_in.get("sixSeaters", 2)))
        total_tables = max(1, two_seaters + four_seaters + six_seaters)

        # --- 4. Mandatory 3-Box Partner Terms & Conditions ---
        terms = body.get("termsAccepted") or {}
        if not (terms.get("accuracyKyc") is True and terms.get("payoutCommission") is True and terms.get("platformPolicyRead") is True):
            self.send_json_response({"success": False, "error": "TERMS_NOT_ACCEPTED: Please read and check all 3 Partner Terms & Conditions boxes before publishing."}, status=400)
            return

        raw_menu = body.get("menu") or []
        menu = [
            d for d in raw_menu
            if isinstance(d, dict) and str(d.get("name", "")).strip() and int(d.get("pricePaise", 0)) > 0
        ]
        if not menu:
            self.send_json_response({"success": False, "error": "EMPTY_MENU: Please add at least 1 dish with a name and price."}, status=400)
            return

        # Generate unique Scoped Owner Secret Key for self-serve deletion/management
        owner_secret = f"OWN-{uuid.uuid4().hex[:6].upper()}"
        venue_id = f"v-{int(time.time())}"

        # Autonomous Cafe Combos (Generated first + Printed at last)
        combos = generate_cafe_combos(menu, printed_combos)

        discount_config = body.get("discountConfig", {
            "enabled": True,
            "discountPercent": 15,
            "minSpendPaise": 20000,
            "sponsoredBy": "cafe"
        })
        happy_hour_cfg = body.get("happyHourConfig") or {
            "enabled": False,
            "startTime": "14:00",
            "endTime": "17:00",
            "discountPercent": 25,
            "minSpendPaise": 15000,
            "weekdaysOnly": False
        }

        kyc_status = "verified" if (session and session.get("role") == "dev") else "pending_review"

        new_venue = {
            "id": venue_id,
            "slug": name.lower().replace(" ", "-"),
            "name": name,
            "tagline": body.get("tagline", "Local Handcrafted Dining"),
            "hubArea": hub_area,
            "address": address,
            "latitude": float(body.get("latitude", 30.3400)),
            "longitude": float(body.get("longitude", 78.0500)),
            "phone": body.get("phone", "+91 99999 00000"),
            "ownerSecret": owner_secret,
            "websiteUrl": website_url,
            "minSpendPaise": min_spend_paise,
            "avgSpendPaise": avg_spend_paise,
            "billAccuracyScore": 100.0,
            "vibeTags": vibe_tags,
            "coverImage": body.get("coverImage", "https://images.unsplash.com/photo-1554118811-1e0d58224f24?auto=format&fit=crop&w=800&q=80"),
            "openTime": open_time,
            "closeTime": close_time,
            "tableConfig": {
                "twoSeaters": two_seaters,
                "fourSeaters": four_seaters,
                "sixSeaters": six_seaters,
                "totalTables": total_tables,
                "totalSeats": two_seaters * 2 + four_seaters * 4 + six_seaters * 6
            },
            "kycStatus": kyc_status,
            "kycDetails": {
                "fssaiNumber": fssai_number,
                "panNumber": pan_number,
                "gstin": gstin,
                "businessType": business_type,
                "ownerEmail": owner_email
            },
            "payoutDetails": {
                "accountHolder": bank_holder,
                "accountNumberMasked": f"XXXX{bank_account[-4:]}" if len(bank_account) >= 4 else "XXXX",
                "accountNumber": bank_account,
                "ifscCode": ifsc_code,
                "upiId": upi_id
            },
            "termsAccepted": {
                "accuracyKyc": True,
                "payoutCommission": True,
                "platformPolicyRead": True,
                "acceptedAt": time.time()
            },
            "menu": menu,
            "menuDocument": menu_document,
            "combos": combos,
            "discountConfig": discount_config,
            "happyHourConfig": happy_hour_cfg,
            "reviews": []
        }

        data = load_data()
        data["venues"].append(new_venue)

        # Auto-link newly registered cafe to the logged-in owner's account & active session
        if session and session.get("role") == "owner":
            session_token = None
            auth_header = self.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                session_token = auth_header[7:].strip()
            elif "session_token=" in self.headers.get("Cookie", ""):
                m = re.search(r"session_token=([^;]+)", self.headers.get("Cookie", ""))
                if m:
                    session_token = m.group(1).strip()
            if session_token and session_token in data.get("sessions", {}):
                data["sessions"][session_token]["linkedVenueId"] = venue_id
            for u in data.get("users", []):
                if u.get("id") == session.get("userId"):
                    u["linkedVenueId"] = venue_id
                    break

        # Continuous Personal ML Self-Learning: record verified menu items
        try:
            ml_engine.record_training_samples(menu)
        except Exception:
            pass

        save_data(data)

        self.send_json_response({
            "success": True,
            "venueId": new_venue["id"],
            "ownerSecret": owner_secret,
            "kycStatus": kyc_status,
            "totalTables": total_tables,
            "combosCount": len(combos),
            "message": f"'{name}' onboarded with {total_tables} tables! KYC status: {kyc_status}."
        })

    def handle_get_owner_reservations(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth
        data = load_data()
        now = time.time()

        expire_stale_holds(data.get("reservations", []), now)

        all_res = data.get("reservations", [])
        if not is_dev:
            all_res = [r for r in all_res if r.get("venueId") == linked_venue_id]

        sorted_res = sorted(all_res, key=lambda x: x.get("createdAt", 0), reverse=True)
        self.send_json_response({"success": True, "reservations": sorted_res, "venueId": linked_venue_id})

    def handle_get_reservation_status(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        res_id = params.get("id", [None])[0] or params.get("holdId", [None])[0]
        data = load_data()
        now = time.time()
        for res in data.get("reservations", []):
            if res.get("id") == res_id or res.get("holdId") == res_id:
                if res.get("status") == "held" and res.get("expiresAt", 0) < now:
                    res["status"] = "expired"
                    res["refundStatus"] = "forfeited_to_cafe"
                    res["refundPercent"] = 0
                    res["policyReason"] = "No-show after 15-minute hold expiry — deposit forfeited to cafe."
                self.send_json_response({"success": True, "reservation": res})
                return
        self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)

    def handle_cancel_reservation(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")

        data = load_data()
        now = time.time()
        matched = False
        target_res = None

        for res in data.get("reservations", []):
            if res.get("id") == res_id or res.get("holdId") == res_id:
                if res.get("status") == "seated":
                    self.send_json_response({"success": False, "error": "ALREADY_SEATED: Seated bookings cannot be cancelled."}, status=400)
                    return
                res["status"] = "cancelled"
                res["cancelledAt"] = now
                expires_at = res.get("expiresAt", now)
                # Automated Refund Policy:
                # Cancelled before hold/arrival window expires => 100% refund eligible; after => forfeited
                if now <= expires_at:
                    res["refundStatus"] = "full_refund_eligible"
                    res["refundPercent"] = 100
                    res["policyReason"] = "Cancelled before arrival window expiry — 100% deposit refund eligible."
                else:
                    res["refundStatus"] = "forfeited_to_cafe"
                    res["refundPercent"] = 0
                    res["policyReason"] = "Cancelled after 15-minute arrival window — deposit forfeited to cafe."
                matched = True
                target_res = res
                break

        if matched:
            # Auto-promote next waitlist guest if a slot just opened
            promoted_guest = None
            for w in data.get("waitlist", []):
                if w.get("venueId") == target_res.get("venueId") and w.get("status") == "waiting":
                    w["status"] = "notified"
                    w["notifiedAt"] = now
                    promoted_guest = w
                    break
            save_data(data)
            self.send_json_response({
                "success": True,
                "message": f"Table hold cancelled. {target_res['policyReason']}",
                "refundStatus": target_res["refundStatus"],
                "refundPercent": target_res["refundPercent"],
                "waitlistPromoted": promoted_guest,
                "reservation": target_res
            })
        else:
            self.send_json_response({"success": False, "error": "Reservation not found."}, status=404)

    def handle_reschedule_reservation(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        scheduled_date = str(body.get("scheduledDate") or "").strip()
        scheduled_time = str(body.get("scheduledTime") or "").strip()
        duration_minutes = max(30, min(240, int(body.get("durationMinutes", 60))))

        if not res_id or not scheduled_date or not scheduled_time:
            self.send_json_response({"success": False, "error": "MISSING_FIELDS: reservationId, scheduledDate, scheduledTime required."}, status=400)
            return

        from datetime import datetime
        try:
            dt = datetime.strptime(f"{scheduled_date} {scheduled_time}", "%Y-%m-%d %H:%M")
        except ValueError:
            self.send_json_response({"success": False, "error": "INVALID_SLOT"}, status=400)
            return

        now = time.time()
        new_start = dt.timestamp()
        if new_start < now - 300:
            self.send_json_response({"success": False, "error": "PAST_SLOT"}, status=400)
            return
        new_end = new_start + duration_minutes * 60

        data = load_data()
        target = next((r for r in data.get("reservations", []) if r.get("id") == res_id or r.get("holdId") == res_id), None)
        if not target:
            self.send_json_response({"success": False, "error": "RESERVATION_NOT_FOUND"}, status=404)
            return
        if target.get("status") in ("seated", "cancelled"):
            self.send_json_response({"success": False, "error": "CANNOT_RESCHEDULE"}, status=400)
            return

        venue = next((v for v in data.get("venues", []) if v.get("id") == target.get("venueId")), None)
        max_tables = int((venue or {}).get("tableConfig", {}).get("totalTables", 8))

        conflicts = 0
        for r in data.get("reservations", []):
            if r.get("id") == target.get("id") or r.get("venueId") != target.get("venueId"):
                continue
            if r.get("status") not in ("held", "confirmed", "paid_confirmed", "seated") or r.get("expiresAt", 0) <= now:
                continue
            rs = r.get("scheduledAt", r.get("createdAt", now))
            re_ = rs + int(r.get("durationMinutes", 60)) * 60
            if rs < new_end and new_start < re_:
                conflicts += 1

        if conflicts >= max_tables:
            self.send_json_response({"success": False, "error": "SLOT_FULL: No tables available at requested new time."}, status=409)
            return

        target["slotMode"] = "scheduled"
        target["scheduledAt"] = new_start
        target["durationMinutes"] = duration_minutes
        target["expiresAt"] = new_start + 900
        target["timeSlot"] = f"Scheduled: {dt.strftime('%d %b, %I:%M %p')}"
        log_audit_event(data, "RESERVATION_RESCHEDULED", "guest", target.get("guestName"), target["id"], {"newSlot": target["timeSlot"]})
        save_data(data)
        self.send_json_response({"success": True, "reservation": target})

    def handle_join_waitlist(self):
        body = self.read_json()
        venue_id = str(body.get("venueId") or "").strip()
        guest_name = str(body.get("guestName") or "Guest").strip()
        phone = str(body.get("phone") or "").strip()
        party_size = int(body.get("partySize", 2))
        if not venue_id:
            self.send_json_response({"success": False, "error": "MISSING_VENUE_ID"}, status=400)
            return
        data = load_data()
        entry = {
            "id": f"wl-{uuid.uuid4().hex[:8]}",
            "venueId": venue_id,
            "guestName": guest_name,
            "phone": phone,
            "partySize": party_size,
            "status": "waiting",
            "createdAt": time.time()
        }
        data.setdefault("waitlist", []).append(entry)
        save_data(data)
        pos = len([w for w in data["waitlist"] if w.get("venueId") == venue_id and w.get("status") == "waiting"])
        self.send_json_response({"success": True, "waitlistEntry": entry, "position": pos})

    def handle_get_waitlist(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        venue_id = params.get("venueId", [""])[0]
        data = load_data()
        entries = [w for w in data.get("waitlist", []) if not venue_id or w.get("venueId") == venue_id]
        self.send_json_response({"success": True, "waitlist": entries})

    def handle_owner_booking_decision(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        decision = str(body.get("decision") or "").strip().lower()
        reason = str(body.get("reason") or "").strip()

        session = self.get_authenticated_session()
        is_dev = session and session.get("role") == "dev"
        linked_venue_id = session.get("impersonatedVenueId") if is_dev else (session.get("linkedVenueId") if session else None)
        if not is_dev and not linked_venue_id:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Owner login required."}, status=403)
            return
        if decision not in ("accept", "reject"):
            self.send_json_response({"success": False, "error": "INVALID_DECISION: Must be 'accept' or 'reject'."}, status=400)
            return

        data = load_data()
        target = next((r for r in data.get("reservations", []) if r.get("id") == res_id or r.get("holdId") == res_id), None)
        if not target:
            self.send_json_response({"success": False, "error": "Reservation not found."}, status=404)
            return
        if not is_dev and target.get("venueId") != linked_venue_id:
            self.send_json_response({"success": False, "error": "FORBIDDEN: Reservation belongs to another venue."}, status=403)
            return

        if decision == "accept":
            target["status"] = "confirmed"
            target["ownerConfirmedAt"] = time.time()
        else:
            target["status"] = "rejected_by_cafe"
            target["rejectedAt"] = time.time()
            target["rejectionReason"] = reason or "Cafe floor is currently at full capacity."
            target["refundStatus"] = "full_refund_eligible"
            target["refundPercent"] = 100

        log_audit_event(data, f"OWNER_BOOKING_{decision.upper()}", "owner", linked_venue_id or "dev", target["id"], {"reason": reason})
        save_data(data)
        self.send_json_response({"success": True, "reservation": target})

    # ---------------------------------------------------------------------------
    # PHASE 4: GROUP DINING SESSIONS & INDIVIDUAL CARTS
    # ---------------------------------------------------------------------------
    def _ist_time_display(self, ts=None):
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        tz_ist = _tz(_td(hours=5, minutes=30))
        dt = _dt.fromtimestamp(ts or time.time(), tz=tz_ist)
        return dt.strftime("%I:%M %p").lstrip("0")

    def _get_session_user_name(self, data, session, fallback="Diner"):
        if not session:
            return fallback
        if session.get("name"):
            return str(session["name"]).strip()[:60]
        uid = session.get("userId")
        u = next((x for x in data.get("users", []) if x.get("id") == uid), None)
        if u and u.get("name"):
            return str(u["name"]).strip()[:60]
        return fallback

    def _find_group_member(self, group, session):
        if not group or not session:
            return None
        uid = session.get("userId")
        if not uid:
            return None
        return next((p for p in group.get("participants", []) if p.get("userId") == uid), None)

    def _enforce_group_lifecycle(self, group, data=None):
        """Auto-close group 24h after full settlement unless keepGroup or unpaid balance exists."""
        if not group or group.get("chatClosed"):
            return False
        split = group.get("split")
        if not split:
            return False
        shares = split.get("shares") or []
        unpaid = sum(max(0, int(s.get("sharePaise", 0))) for s in shares if s.get("status") != "paid")
        if unpaid > 0:
            group["closeAt"] = None
            return False
        if group.get("keepGroup"):
            group["closeAt"] = None
            return False
        close_at = group.get("closeAt")
        if close_at and time.time() >= float(close_at):
            group["participants"] = [p for p in group.get("participants", []) if p.get("isOrganiser")]
            group["chatClosed"] = True
            group["status"] = "closed"
            group.setdefault("messages", []).append({
                "id": f"msg-{uuid.uuid4().hex[:8]}",
                "senderId": "system",
                "senderName": "DineDynamic",
                "type": "system",
                "text": "Group closed automatically 24 hours after all shares were paid.",
                "timestamp": time.time(),
                "timeDisplay": self._ist_time_display()
            })
            return True
        return False

    def _append_group_message(self, group, sender_id, sender_name, text, msg_type="text", payload=None):
        msg = {
            "id": f"msg-{uuid.uuid4().hex[:8]}",
            "senderId": sender_id,
            "senderName": sender_name,
            "type": msg_type,
            "text": text,
            "payload": payload or {},
            "timestamp": time.time(),
            "timeDisplay": self._ist_time_display()
        }
        group.setdefault("messages", []).append(msg)
        return msg

    def handle_create_group(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return

        body = self.read_json()
        group_name = str(body.get("groupName") or body.get("name") or "").strip()[:80]
        venue_id = str(body.get("venueId") or "").strip()
        req_venue_ids = [str(x).strip() for x in (body.get("venueIds") or []) if str(x).strip()][:3]
        organiser_name = str(session.get("name") or body.get("organiserName") or "Group Host").strip()[:60]
        date_str = str(body.get("date") or "").strip()
        time_str = str(body.get("time") or "19:30").strip()
        guest_limit = max(2, min(20, int(body.get("guestLimit", 5))))
        budget_pp = max(6000, int(body.get("budgetPerPersonPaise", 30000)))
        dietary_prefs = body.get("dietaryPrefs") or {"vegOnly": False, "allergens": []}

        data = load_data()
        venues = data.get("venues", [])
        if req_venue_ids:
            picked = [v for v in venues if v.get("id") in req_venue_ids][:3]
        elif venue_id:
            v = next((v for v in venues if v.get("id") == venue_id), None)
            picked = [v] if v else []
        else:
            picked = [v for v in venues if v.get("isApproved", True) is not False][:3]

        if not picked:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        if not group_name:
            group_name = f"Dine at {picked[0]['name']}"

        group_id = f"GRP-{uuid.uuid4().hex[:6].upper()}"
        invite_token = secrets.token_urlsafe(12)
        host_id = f"p-{uuid.uuid4().hex[:6]}"
        host_uid = session.get("userId")
        now = time.time()

        shortlisted = []
        for idx, v in enumerate(picked):
            combo = solve_knapsack_combo(v.get("menu", []), budget_pp)
            shortlisted.append({
                "venueId": v["id"],
                "name": v["name"],
                "coverImage": v.get("coverImage", ""),
                "hubArea": v.get("hubArea", "Dehradun"),
                "avgSpendPaise": v.get("avgSpendPaise", 0),
                "bestCombo": combo,
                "votes": [host_id] if idx == 0 else []
            })

        group = {
            "groupId": group_id,
            "groupName": group_name,
            "inviteToken": invite_token,
            "mode": "vote" if len(shortlisted) > 1 else "open",
            "votingOpen": True,
            "winningVenueId": None,
            "pinnedVenue": None,
            "shortlistedVenues": shortlisted,
            "venueId": picked[0]["id"],
            "venueName": picked[0]["name"],
            "date": date_str,
            "time": time_str,
            "guestLimit": guest_limit,
            "budgetPerPersonPaise": budget_pp,
            "organiserId": host_id,
            "organiserUserId": host_uid,
            "organiserName": organiser_name,
            "status": "voting" if len(shortlisted) > 1 else "open",
            "chatClosed": False,
            "keepGroup": False,
            "closeAt": None,
            "split": None,
            "messages": [],
            "createdAt": now,
            "expiresAt": now + 86400 * 7,
            "participants": [{
                "participantId": host_id,
                "userId": host_uid,
                "name": organiser_name,
                "isOrganiser": True,
                "dietaryPrefs": dietary_prefs,
                "cart": [],
                "totalPaise": 0,
                "paymentStatus": "pending"
            }]
        }
        self._append_group_message(group, "system", "DineDynamic", f"{organiser_name} created \"{group_name}\".", "system")
        data.setdefault("groups", []).append(group)
        save_data(data)
        self.send_json_response({
            "success": True,
            "group": group,
            "participantId": host_id,
            "shareUrl": f"/?group={group_id}&invite={invite_token}"
        })

    def handle_create_group_plan(self):
        return self.handle_create_group()

    def handle_group_invite_preview(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        group_id = params.get("groupId", [""])[0]
        invite_token = params.get("inviteToken", [""])[0]
        data = load_data()
        group = next((
            g for g in data.get("groups", [])
            if (group_id and g.get("groupId") == group_id) or (invite_token and g.get("inviteToken") == invite_token)
        ), None)
        if not group:
            self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
            return
        self.send_json_response({
            "success": True,
            "preview": {
                "groupId": group["groupId"],
                "groupName": group.get("groupName") or group.get("venueName"),
                "date": group.get("date"),
                "time": group.get("time"),
                "guestLimit": group.get("guestLimit", 5),
                "memberCount": len(group.get("participants", [])),
                "organiserName": group.get("organiserName", "Host"),
                "chatClosed": bool(group.get("chatClosed"))
            }
        })

    def handle_group_list(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        uid = session.get("userId")
        data = load_data()
        changed = False
        my_groups = []
        for g in data.get("groups", []):
            if self._enforce_group_lifecycle(g, data):
                changed = True
            if any(p.get("userId") == uid for p in g.get("participants", [])):
                my_groups.append(g)
        if changed:
            save_data(data)
        self.send_json_response({"success": True, "groups": my_groups})

    def handle_vote_group_venue(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        venue_id = str(body.get("venueId") or "").strip()

        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            member = self._find_group_member(group, session)
            if not member:
                self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
                return
            if not group.get("votingOpen", False):
                self.send_json_response({"success": False, "error": "VOTING_CLOSED"}, status=409)
                return
            shortlisted = group.get("shortlistedVenues") or []
            target = next((s for s in shortlisted if s.get("venueId") == venue_id), None)
            if not target:
                self.send_json_response({"success": False, "error": "VENUE_NOT_SHORTLISTED"}, status=404)
                return
            pid = member["participantId"]
            for s in shortlisted:
                votes = [v for v in s.get("votes", []) if v != pid]
                if s["venueId"] == venue_id:
                    votes.append(pid)
                s["votes"] = votes
            save_data(data)
        self.send_json_response({"success": True, "group": group})

    def handle_finalize_group_vote(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        tie_winner_id = str(body.get("winnerVenueId") or "").strip()
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            if group.get("organiserUserId") != session.get("userId"):
                self.send_json_response({"success": False, "error": "OWNER_ONLY"}, status=403)
                return
            shortlisted = group.get("shortlistedVenues") or []
            if not shortlisted:
                self.send_json_response({"success": False, "error": "NO_SHORTLISTED_VENUES"}, status=400)
                return
            max_votes = max(len(s.get("votes", [])) for s in shortlisted)
            tied = [s for s in shortlisted if len(s.get("votes", [])) == max_votes]
            if len(tied) > 1 and not tie_winner_id:
                self.send_json_response({
                    "success": False,
                    "error": "TIE_BREAK_REQUIRED",
                    "tiedVenues": [{"venueId": s["venueId"], "name": s["name"], "votes": len(s.get("votes", []))} for s in tied]
                }, status=409)
                return
            winner = next((s for s in tied if s["venueId"] == tie_winner_id), None) if tie_winner_id else tied[0]
            if not winner:
                winner = tied[0]
            group["votingOpen"] = False
            group["status"] = "open"
            group["winningVenueId"] = winner["venueId"]
            group["venueId"] = winner["venueId"]
            group["venueName"] = winner["name"]
            group["pinnedVenue"] = {
                "venueId": winner["venueId"],
                "name": winner["name"],
                "hubArea": winner.get("hubArea", "Dehradun"),
                "votes": len(winner.get("votes", []))
            }
            self._append_group_message(
                group, "system", "DineDynamic",
                f"Winning cafe: {winner['name']} ({len(winner.get('votes', []))} votes).",
                "pinned_winner",
                {"venueId": winner["venueId"], "venueName": winner["name"]}
            )
            save_data(data)
        self.send_json_response({"success": True, "group": group, "winningVenueId": winner["venueId"]})

    def handle_get_group_status(self, parsed):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        params = urllib.parse.parse_qs(parsed.query)
        group_id = params.get("groupId", [""])[0]
        invite_token = params.get("inviteToken", [""])[0]
        data = load_data()
        group = next((
            g for g in data.get("groups", [])
            if (group_id and g.get("groupId") == group_id) or (invite_token and g.get("inviteToken") == invite_token)
        ), None)
        if not group:
            self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
            return
        if self._enforce_group_lifecycle(group, data):
            save_data(data)
        member = self._find_group_member(group, session)
        if not member:
            self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
            return
        group_total = sum(p.get("totalPaise", 0) for p in group.get("participants", []))
        self.send_json_response({
            "success": True,
            "group": group,
            "participantId": member["participantId"],
            "isOwner": group.get("organiserUserId") == session.get("userId"),
            "groupTotalPaise": group_total
        })

    def handle_join_group(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        invite_token = str(body.get("inviteToken") or "").strip()
        name = str(body.get("name") or "Friend").strip()[:60]
        dietary_prefs = body.get("dietaryPrefs") or {"vegOnly": False, "allergens": []}

        with db.atomic_lock():
            data = load_data()
            name = self._get_session_user_name(data, session, name)
            group = next((
                g for g in data.get("groups", [])
                if (group_id and g.get("groupId") == group_id) or (invite_token and g.get("inviteToken") == invite_token)
            ), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            existing = self._find_group_member(group, session)
            if existing:
                self.send_json_response({"success": True, "group": group, "participantId": existing["participantId"]})
                return
            if group.get("chatClosed"):
                self.send_json_response({"success": False, "error": "GROUP_CLOSED"}, status=410)
                return
            if len(group.get("participants", [])) >= group.get("guestLimit", 5):
                self.send_json_response({"success": False, "error": "GROUP_FULL"}, status=409)
                return

            pid = f"p-{uuid.uuid4().hex[:6]}"
            participant = {
                "participantId": pid,
                "userId": session.get("userId"),
                "name": name,
                "isOrganiser": False,
                "dietaryPrefs": dietary_prefs,
                "cart": [],
                "totalPaise": 0,
                "paymentStatus": "pending"
            }
            group["participants"].append(participant)
            self._append_group_message(group, "system", "DineDynamic", f"{name} joined the group.", "system")
            save_data(data)
        self.send_json_response({"success": True, "group": group, "participantId": pid})

    def handle_leave_group(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            member = self._find_group_member(group, session)
            if not member:
                self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
                return
            if member.get("isOrganiser"):
                self.send_json_response({"success": False, "error": "ORGANISER_CANNOT_LEAVE"}, status=400)
                return
            pid = member["participantId"]
            group["participants"] = [p for p in group.get("participants", []) if p.get("participantId") != pid]
            for s in group.get("shortlistedVenues") or []:
                s["votes"] = [v for v in s.get("votes", []) if v != pid]
            self._append_group_message(group, "system", "DineDynamic", f"{member['name']} left the group.", "system")
            save_data(data)
        self.send_json_response({"success": True, "group": group})

    def handle_group_remove_member(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        target_pid = str(body.get("participantId") or "").strip()
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            if group.get("organiserUserId") != session.get("userId"):
                self.send_json_response({"success": False, "error": "OWNER_ONLY"}, status=403)
                return
            target = next((p for p in group.get("participants", []) if p.get("participantId") == target_pid), None)
            if not target:
                self.send_json_response({"success": False, "error": "PARTICIPANT_NOT_FOUND"}, status=404)
                return
            if target.get("isOrganiser"):
                self.send_json_response({"success": False, "error": "CANNOT_REMOVE_OWNER"}, status=400)
                return
            group["participants"] = [p for p in group.get("participants", []) if p.get("participantId") != target_pid]
            for s in group.get("shortlistedVenues") or []:
                s["votes"] = [v for v in s.get("votes", []) if v != target_pid]
            self._append_group_message(group, "system", "DineDynamic", f"{target['name']} was removed by the group owner.", "system")
            save_data(data)
        self.send_json_response({"success": True, "group": group})

    def handle_group_chat_get(self, parsed):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        params = urllib.parse.parse_qs(parsed.query)
        group_id = params.get("groupId", [""])[0]
        data = load_data()
        group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
        if not group:
            self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
            return
        if self._enforce_group_lifecycle(group, data):
            save_data(data)
        if not self._find_group_member(group, session):
            self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
            return
        self.send_json_response({
            "success": True,
            "messages": group.get("messages", []),
            "chatClosed": bool(group.get("chatClosed")),
            "pinnedVenue": group.get("pinnedVenue"),
            "split": group.get("split"),
            "closeAt": group.get("closeAt"),
            "keepGroup": bool(group.get("keepGroup"))
        })

    def handle_group_chat_post(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        text = str(body.get("text") or "").strip()[:500]
        if not text:
            self.send_json_response({"success": False, "error": "EMPTY_MESSAGE"}, status=400)
            return
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            if self._enforce_group_lifecycle(group, data):
                save_data(data)
            member = self._find_group_member(group, session)
            if not member:
                self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
                return
            if group.get("chatClosed"):
                self.send_json_response({"success": False, "error": "CHAT_CLOSED"}, status=409)
                return
            msg = self._append_group_message(group, member["userId"], member["name"], text, "text")
            save_data(data)
        self.send_json_response({"success": True, "message": msg, "messages": group.get("messages", [])})

    def handle_group_split_create(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        mode = str(body.get("mode") or "equal").strip()
        total_paise = max(0, int(body.get("totalPaise", 0)))
        if mode not in ("equal", "item_wise"):
            self.send_json_response({"success": False, "error": "INVALID_SPLIT_MODE"}, status=400)
            return

        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            member = self._find_group_member(group, session)
            if not member:
                self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
                return
            members = group.get("participants", [])
            if not members:
                self.send_json_response({"success": False, "error": "NO_MEMBERS"}, status=400)
                return

            if mode == "equal":
                if total_paise <= 0:
                    total_paise = sum(int(p.get("totalPaise", 0)) for p in members)
                if total_paise <= 0:
                    self.send_json_response({"success": False, "error": "INVALID_TOTAL"}, status=400)
                    return
                n = len(members)
                base = total_paise // n
                rem = total_paise % n
                shares = []
                for idx, p in enumerate(members):
                    amt = base + (1 if idx < rem else 0)
                    shares.append({
                        "participantId": p["participantId"],
                        "userId": p.get("userId"),
                        "name": p["name"],
                        "sharePaise": amt,
                        "status": "pending",
                        "verifiedBy": None,
                        "txnId": None,
                        "paidAt": None
                    })
            else:
                item_totals = [max(0, int(p.get("totalPaise", 0))) for p in members]
                sum_items = sum(item_totals)
                if total_paise <= 0:
                    total_paise = sum_items
                if total_paise <= 0:
                    self.send_json_response({"success": False, "error": "NO_ORDERED_ITEMS"}, status=400)
                    return
                if sum_items <= 0:
                    self.send_json_response({"success": False, "error": "NO_ORDERED_ITEMS"}, status=400)
                    return
                raw_shares = [(total_paise * t) // sum_items for t in item_totals]
                diff = total_paise - sum(raw_shares)
                for idx in range(diff):
                    raw_shares[idx % len(raw_shares)] += 1
                shares = []
                for p, amt in zip(members, raw_shares):
                    shares.append({
                        "participantId": p["participantId"],
                        "userId": p.get("userId"),
                        "name": p["name"],
                        "sharePaise": amt,
                        "status": "pending",
                        "verifiedBy": None,
                        "txnId": None,
                        "paidAt": None
                    })

            split_id = f"GSPLIT-{uuid.uuid4().hex[:6].upper()}"
            split_obj = {
                "splitId": split_id,
                "mode": mode,
                "totalPaise": total_paise,
                "paidPaise": 0,
                "unpaidPaise": total_paise,
                "createdAt": time.time(),
                "shares": shares
            }
            group["split"] = split_obj
            group["closeAt"] = None

            notifs = data.setdefault("notifications", {})
            for sh in shares:
                uid = sh.get("userId")
                amt_rs = f"₹{sh['sharePaise'] / 100:.2f}".rstrip("0").rstrip(".")
                if uid:
                    notifs.setdefault(uid, []).insert(0, {
                        "id": f"notif-{uuid.uuid4().hex[:8]}",
                        "type": "group_split_share",
                        "groupId": group_id,
                        "groupName": group.get("groupName") or group.get("venueName"),
                        "sharePaise": sh["sharePaise"],
                        "message": f"Your share in {group.get('groupName') or group.get('venueName')} is {amt_rs}.",
                        "read": False,
                        "createdAt": time.time()
                    })
                self._append_group_message(
                    group, "system", "DineDynamic",
                    f"{sh['name']}'s share ({mode.replace('_', ' ')}): {amt_rs}",
                    "split_share",
                    {"targetUserId": uid, "targetParticipantId": sh["participantId"], "sharePaise": sh["sharePaise"]}
                )
            save_data(data)
        self.send_json_response({"success": True, "group": group, "split": split_obj})

    def _finalize_group_share_payment(self, data, group, share, verified_by, payment_method, txn_id):
        share["status"] = "paid"
        share["verifiedBy"] = verified_by
        share["txnId"] = txn_id
        share["paidAt"] = time.time()
        split = group["split"]
        shares = split.get("shares", [])
        paid_paise = sum(int(s.get("sharePaise", 0)) for s in shares if s.get("status") == "paid")
        unpaid_paise = max(0, int(split.get("totalPaise", 0)) - paid_paise)
        split["paidPaise"] = paid_paise
        split["unpaidPaise"] = unpaid_paise

        amt_rs = f"₹{share['sharePaise'] / 100:.2f}".rstrip("0").rstrip(".")
        receipt = {
            "id": txn_id,
            "orderId": split["splitId"],
            "groupId": group["groupId"],
            "groupName": group.get("groupName") or group.get("venueName"),
            "venueId": group.get("venueId"),
            "venueName": group.get("venueName"),
            "userId": share.get("userId"),
            "guestName": share.get("name"),
            "payablePaise": share["sharePaise"],
            "paymentMethod": payment_method,
            "verifiedBy": verified_by,
            "status": "paid_confirmed",
            "timestamp": time.time()
        }
        data.setdefault("payments", []).append(receipt)
        self._append_group_message(
            group, "system", "DineDynamic",
            f"{share['name']} paid {amt_rs} ({verified_by}).",
            "payment_receipt",
            {"txnId": txn_id, "sharePaise": share["sharePaise"], "userId": share.get("userId")}
        )
        if unpaid_paise == 0 and not group.get("keepGroup"):
            group["closeAt"] = time.time() + 86400
            self._append_group_message(
                group, "system", "DineDynamic",
                "All shares are paid! This group will close automatically in 24 hours unless the owner taps Keep group.",
                "system"
            )
        return receipt

    def handle_group_split_verify_payment(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        payment_method = str(body.get("paymentMethod") or "upi_gpay").strip()
        if payment_method not in ("upi_gpay", "upi_qr", "card"):
            self.send_json_response({"success": False, "error": "INVALID_PAYMENT_METHOD"}, status=400)
            return

        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group or not group.get("split"):
                self.send_json_response({"success": False, "error": "SPLIT_NOT_FOUND"}, status=404)
                return
            member = self._find_group_member(group, session)
            if not member:
                self.send_json_response({"success": False, "error": "NOT_A_MEMBER"}, status=403)
                return
            target_pid = str(body.get("participantId") or member["participantId"]).strip()
            share = next((s for s in group["split"].get("shares", []) if s.get("participantId") == target_pid), None)
            if not share:
                self.send_json_response({"success": False, "error": "SHARE_NOT_FOUND"}, status=404)
                return
            if share.get("userId") != session.get("userId") and group.get("organiserUserId") != session.get("userId"):
                self.send_json_response({"success": False, "error": "FORBIDDEN_SHARE"}, status=403)
                return
            if share.get("status") == "paid":
                self.send_json_response({"success": True, "group": group, "alreadyPaid": True})
                return
            txn_id = f"TXN-GRP-{int(time.time() * 1000) % 1000000:06d}"
            receipt = self._finalize_group_share_payment(data, group, share, "server_verified", payment_method, txn_id)
            save_data(data)
        self.send_json_response({"success": True, "group": group, "receipt": receipt})

    def handle_group_split_confirm_cash(self):
        session = self.get_authenticated_session()
        if not session or session.get("role") != "owner":
            self.send_json_response({"success": False, "error": "CAFE_OWNER_ONLY"}, status=403)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        target_pid = str(body.get("participantId") or "").strip()
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group or not group.get("split"):
                self.send_json_response({"success": False, "error": "SPLIT_NOT_FOUND"}, status=404)
                return
            if session.get("linkedVenueId") and session.get("linkedVenueId") != group.get("venueId"):
                self.send_json_response({"success": False, "error": "WRONG_CAFE_OWNER"}, status=403)
                return
            share = next((s for s in group["split"].get("shares", []) if s.get("participantId") == target_pid), None)
            if not share:
                self.send_json_response({"success": False, "error": "SHARE_NOT_FOUND"}, status=404)
                return
            txn_id = f"CASH-GRP-{int(time.time() * 1000) % 1000000:06d}"
            receipt = self._finalize_group_share_payment(data, group, share, "cafe_cash_confirmed", "cash", txn_id)
            save_data(data)
        self.send_json_response({"success": True, "group": group, "receipt": receipt})

    def handle_group_keep(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        with db.atomic_lock():
            data = load_data()
            group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
            if not group:
                self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
                return
            if group.get("organiserUserId") != session.get("userId"):
                self.send_json_response({"success": False, "error": "OWNER_ONLY"}, status=403)
                return
            group["keepGroup"] = True
            group["closeAt"] = None
            group["chatClosed"] = False
            if group.get("status") == "closed":
                group["status"] = "open"
            self._append_group_message(group, "system", "DineDynamic", "Owner kept this group open for your next visit.", "system")
            save_data(data)
        self.send_json_response({"success": True, "group": group})

    def handle_group_notifications(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED"}, status=401)
            return
        uid = session.get("userId")
        data = load_data()
        notifs = data.get("notifications", {}).get(uid, [])
        receipts = [p for p in data.get("payments", []) if p.get("userId") == uid]
        self.send_json_response({"success": True, "notifications": notifs, "receipts": receipts})

    def handle_update_group_cart(self):
        body = self.read_json()
        group_id = str(body.get("groupId") or "").strip()
        pid = str(body.get("participantId") or "").strip()
        items_in = body.get("items", [])

        data = load_data()
        group = next((g for g in data.get("groups", []) if g.get("groupId") == group_id), None)
        if not group:
            self.send_json_response({"success": False, "error": "GROUP_NOT_FOUND"}, status=404)
            return
        participant = next((p for p in group.get("participants", []) if p.get("participantId") == pid), None)
        if not participant:
            self.send_json_response({"success": False, "error": "PARTICIPANT_NOT_FOUND"}, status=404)
            return
        venue = next((v for v in data.get("venues", []) if v.get("id") == group.get("venueId")), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        # Never invent menu prices: look up verified menu item prices
        menu_lookup = {m["name"].strip().lower(): m for m in venue.get("menu", []) if m.get("isAvailable", True)}
        verified_cart = []
        total_paise = 0
        for it in items_in:
            m_name = str(it.get("name") or "").strip()
            qty = max(1, int(it.get("qty", 1)))
            menu_item = menu_lookup.get(m_name.lower())
            if not menu_item:
                self.send_json_response({"success": False, "error": f"UNAVAILABLE_OR_INVALID_ITEM: {m_name}"}, status=400)
                return
            unit_p = int(menu_item["pricePaise"])
            line_p = unit_p * qty
            total_paise += line_p
            verified_cart.append({"name": menu_item["name"], "qty": qty, "pricePaise": unit_p, "lineTotalPaise": line_p})

        budget_pp = int(group.get("budgetPerPersonPaise", 30000))
        participant["cart"] = verified_cart
        participant["totalPaise"] = total_paise
        save_data(data)

        self.send_json_response({
            "success": True,
            "participant": participant,
            "withinBudget": total_paise <= budget_pp,
            "remainingPaise": max(0, budget_pp - total_paise),
            "groupTotalPaise": sum(p.get("totalPaise", 0) for p in group.get("participants", []))
        })

    def handle_submit_review(self):
        body = self.read_json()
        venue_id = str(body.get("venueId") or "").strip()
        reservation_id = str(body.get("reservationId") or "").strip()
        otp = str(body.get("checkInOtp") or "").strip()
        comment = str(body.get("comment") or "").strip()
        try:
            rating = int(body.get("rating", 5))
        except (TypeError, ValueError):
            rating = 5
        rating = max(1, min(5, rating))

        if not venue_id:
            self.send_json_response({"success": False, "error": "MISSING_VENUE_ID"}, status=400)
            return

        session = self.get_authenticated_session()
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        # Verified Diner Check: must match a SEATED reservation at this venue
        matched_res = None
        for r in data.get("reservations", []):
            if r.get("venueId") != venue_id or r.get("status") != "seated":
                continue
            if (reservation_id and (r.get("id") == reservation_id or r.get("holdId") == reservation_id)) or (otp and r.get("checkInOtp") == otp):
                matched_res = r
                break

        if not matched_res:
            self.send_json_response({
                "success": False,
                "error": "VERIFIED_DINER_REQUIRED: Only diners who checked in via OTP and were seated can post a Verified Diner review."
            }, status=403)
            return

        reviews = venue.setdefault("reviews", [])
        if any(rv.get("reservationId") == matched_res["id"] for rv in reviews):
            self.send_json_response({"success": False, "error": "ALREADY_REVIEWED: Review already submitted for this visit."}, status=409)
            return

        def _clamp_r(val, default):
            try:
                return max(1, min(5, int(val)))
            except (TypeError, ValueError):
                return default
        food_rating = _clamp_r(body.get("foodRating"), rating)
        service_rating = _clamp_r(body.get("serviceRating"), rating)
        ambience_rating = _clamp_r(body.get("ambienceRating"), rating)

        review_entry = {
            "id": f"rev-{uuid.uuid4().hex[:8]}",
            "reservationId": matched_res["id"],
            "guestName": matched_res.get("guestName") or (session.get("name") if session else "Verified Diner"),
            "rating": rating,
            "foodRating": food_rating,
            "serviceRating": service_rating,
            "ambienceRating": ambience_rating,
            "comment": comment or "Great ambience and smooth check-in!",
            "verifiedDiner": True,
            "createdAt": time.time()
        }
        reviews.insert(0, review_entry)
        venue["rating"] = round(sum(r.get("rating", 5) for r in reviews) / len(reviews), 1)
        save_data(data)

        self.send_json_response({
            "success": True,
            "review": review_entry,
            "verifiedRating": venue["rating"],
            "reviewsCount": len(reviews)
        })

    def handle_owner_seat_reservation(self):
        body = self.read_json()
        res_id = body.get("reservationId")
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth

        data = load_data()
        matched = False
        target_res = None

        for res in data.get("reservations", []):
            if res.get("id") == res_id:
                # Enforce ownership: owner can only act on their own venue
                if not is_dev and res.get("venueId") != linked_venue_id:
                    self.send_json_response({"success": False, "error": "FORBIDDEN: This reservation belongs to another venue."}, status=403)
                    return
                res["status"] = "seated"
                res["seatedAt"] = time.time()
                matched = True
                target_res = res
                break

        if matched:
            save_data(data)
            self.send_json_response({"success": True, "message": f"{target_res.get('guestName', 'Guest')} marked as Seated at {target_res.get('tableName', 'Table')}!", "reservation": target_res})
        else:
            self.send_json_response({"success": False, "error": "Reservation not found."}, status=404)

    def handle_verify_checkin(self):
        body = self.read_json()
        otp = body.get("otp")
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth

        data = load_data()
        matched = False
        target_res = None

        for res in data["reservations"]:
            if res.get("checkInOtp") == otp and res["status"] in ["held", "confirmed", "paid_confirmed"]:
                # Scope: owner can only check-in guests from their own venue
                if not is_dev and res.get("venueId") != linked_venue_id:
                    self.send_json_response({"success": False, "error": "FORBIDDEN: This booking is at a different venue."}, status=403)
                    return
                res["status"] = "seated"
                res["seatedAt"] = time.time()
                matched = True
                target_res = res
                break

        if matched:
            save_data(data)
            self.send_json_response({
                "success": True, 
                "message": f"OTP Verified! {target_res.get('guestName', 'Guest')} marked as Seated at {target_res.get('tableName', 'Table')}.",
                "reservation": target_res
            })
        else:
            self.send_json_response({"success": False, "error": "INVALID_OTP: No active booking found with this code."}, status=400)

    def handle_calculate_bill(self):
        body = self.read_json()
        venue_id = body.get("venueId")
        items = body.get("items", [])
        party_size = int(body.get("partySize", 2))
        deposit_percent = int(body.get("depositPercent", 25))

        data = load_data()
        venue = next((v for v in data["venues"] if v["id"] == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        item_subtotal_paise = 0
        normalized_items = []
        for it in items:
            name = it.get("name", "")
            qty = max(1, int(it.get("qty", 1)))
            price_paise = int(it.get("pricePaise", 0))
            notes = it.get("notes", "").strip()
            item_subtotal_paise += price_paise * qty
            normalized_items.append({
                "name": name,
                "qty": qty,
                "pricePaise": price_paise,
                "lineTotalPaise": price_paise * qty,
                "notes": notes
            })

        discount_cfg = get_effective_discount(venue)
        discount_percent = 0
        discount_paise = 0
        if discount_cfg.get("enabled", True) and item_subtotal_paise >= discount_cfg.get("minSpendPaise", 0):
            discount_percent = int(discount_cfg.get("discountPercent", 15))
            discount_paise = (item_subtotal_paise * discount_percent) // 100

        tax_inclusive = bool(venue.get("taxInclusive", True))
        gst_pct = 0 if tax_inclusive else int(venue.get("gstPercent", 5))
        net_after_disc = max(0, item_subtotal_paise - discount_paise)
        gst_paise = 0 if tax_inclusive else math.ceil(net_after_disc * gst_pct / 100)
        platform_fee_paise = 2000 # Flat ₹20 platform convenience fee
        gross_total_paise = net_after_disc + gst_paise + platform_fee_paise
        res_ref = str(body.get("reservationId") or body.get("holdId") or "").strip()
        deposit_credited_paise = 0
        if res_ref:
            matched_res = next(
                (r for r in data.get("reservations", []) if r.get("id") == res_ref or r.get("holdId") == res_ref),
                None
            )
            if matched_res and matched_res.get("depositAdjustsToBill"):
                deposit_credited_paise = int(matched_res.get("depositPaidPaise") or 0)
                if deposit_credited_paise == 0 and matched_res.get("paymentStatus") == "deposit_paid":
                    deposit_credited_paise = int(matched_res.get("depositRequiredPaise") or 0)
        final_total_paise = max(0, gross_total_paise - deposit_credited_paise)
        deposit_paise = (final_total_paise * deposit_percent) // 100
        balance_paise = final_total_paise - deposit_paise
        per_person_paise = final_total_paise // max(1, party_size)

        self.send_json_response({
            "success": True,
            "venueId": venue_id,
            "venueName": venue["name"],
            "partySize": party_size,
            "items": normalized_items,
            "itemSubtotalPaise": item_subtotal_paise,
            "discountPercent": discount_percent,
            "discountPaise": discount_paise,
            "taxInclusive": tax_inclusive,
            "gstPercent": gst_pct,
            "gstPaise": gst_paise,
            "platformFeePaise": platform_fee_paise,
            "depositCreditedPaise": deposit_credited_paise,
            "finalTotalPaise": final_total_paise,
            "depositPercent": deposit_percent,
            "depositPaise": deposit_paise,
            "balancePaise": balance_paise,
            "perPersonPaise": per_person_paise
        })

    def handle_trigger_prep(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        eta_minutes = int(body.get("etaMinutes", 15))
        gps_only = bool(body.get("gpsProximityOnly", False))
        customer_confirmed = body.get("customerConfirmed", True)

        # Invariant: Never auto-start food prep simply because GPS indicates proximity
        if gps_only and not customer_confirmed:
            self.send_json_response({
                "success": False,
                "error": "CONFIRMATION_REQUIRED: Customer arrival confirmation is required before alerting the kitchen."
            }, status=400)
            return

        data = load_data()
        target = None
        for res in data.get("reservations", []):
            if res.get("id") == res_id or res.get("holdId") == res_id:
                res["prepStatus"] = "requested"
                res["prepRequestedAt"] = time.time()
                res["etaMinutes"] = eta_minutes
                res["customerArrivalConfirmed"] = True
                target = res
                break

        if target:
            save_data(data)
            self.send_json_response({
                "success": True,
                "message": "Kitchen alerted! Waiting for chef to tap Start Cooking.",
                "reservation": target
            })
        else:
            self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)

    def handle_report_delay(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        delay_minutes = max(5, min(120, int(body.get("delayMinutes", 15))))
        reason = str(body.get("reason") or "Traffic delay").strip()

        data = load_data()
        target = next((r for r in data.get("reservations", []) if r.get("id") == res_id or r.get("holdId") == res_id), None)
        if not target:
            self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)
            return

        target["etaMinutes"] = int(target.get("etaMinutes", 15)) + delay_minutes
        target["travelDelayed"] = True
        target["delayReason"] = reason
        target["expiresAt"] = max(target.get("expiresAt", time.time()), time.time()) + (delay_minutes * 60)
        log_audit_event(data, "TRAVEL_DELAY_REPORTED", "guest", target.get("guestName"), target["id"], {"delayMinutes": delay_minutes})
        save_data(data)
        self.send_json_response({"success": True, "reservation": target, "newEtaMinutes": target["etaMinutes"]})

    def handle_owner_confirm_items(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        session = self.get_authenticated_session()
        is_dev = session and session.get("role") == "dev"
        linked_venue_id = session.get("impersonatedVenueId") if is_dev else (session.get("linkedVenueId") if session else None)
        if not is_dev and not linked_venue_id:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED: Owner login required."}, status=403)
            return

        data = load_data()
        target = next((r for r in data.get("reservations", []) if r.get("id") == res_id or r.get("holdId") == res_id), None)
        if not target:
            self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)
            return
        if not is_dev and target.get("venueId") != linked_venue_id:
            self.send_json_response({"success": False, "error": "FORBIDDEN"}, status=403)
            return

        target["itemsConfirmedByCafe"] = True
        target["itemsConfirmedAt"] = time.time()
        save_data(data)
        self.send_json_response({"success": True, "reservation": target})

    def handle_owner_start_cooking(self):
        body = self.read_json()
        res_id = body.get("reservationId") or body.get("holdId")
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth

        data = load_data()
        target = None
        for res in data.get("reservations", []):
            if res.get("id") == res_id or res.get("holdId") == res_id:
                if not is_dev and res.get("venueId") != linked_venue_id:
                    self.send_json_response({"success": False, "error": "FORBIDDEN: This order belongs to another venue."}, status=403)
                    return
                res["prepStatus"] = "cooking"
                res["prepStartedAt"] = time.time()
                target = res
                break

        if target:
            save_data(data)
            self.send_json_response({
                "success": True,
                "message": f"Cooking started! 15-minute timer is now live for Table {target.get('tableName', '')}.",
                "reservation": target
            })
        else:
            self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)

    def handle_owner_kitchen_ready(self):
        body = self.read_json()
        res_id = body.get("reservationId")
        auth = self.require_owner()
        if not auth:
            return
        is_dev, linked_venue_id = auth

        data = load_data()
        target = None
        for res in data.get("reservations", []):
            if res.get("id") == res_id:
                if not is_dev and res.get("venueId") != linked_venue_id:
                    self.send_json_response({"success": False, "error": "FORBIDDEN: This order belongs to another venue."}, status=403)
                    return
                res["prepStatus"] = "ready"
                res["prepCompletedAt"] = time.time()
                target = res
                break

        if target:
            save_data(data)
            self.send_json_response({
                "success": True,
                "message": f"Order marked as ready and plated for Table {target.get('tableName', '')}!",
                "reservation": target
            })
        else:
            self.send_json_response({"success": False, "error": "Reservation not found"}, status=404)

    def handle_payment_create_order(self):
        body = self.read_json()

        venue_id = body.get("venueId")
        bill_paise = int(body.get("billPaise", 0))
        party_size = int(body.get("partySize", 2))
        party_type = body.get("partyType", "Couple")

        data = load_data()
        venue = next((v for v in data["venues"] if v["id"] == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        # Check venue's discount configuration (funded 100% by the cafe)
        discount_cfg = get_effective_discount(venue)
        discount_paise = 0
        discount_percent = 0

        if discount_cfg.get("enabled", True) and bill_paise >= discount_cfg.get("minSpendPaise", 0):
            discount_percent = int(discount_cfg.get("discountPercent", 15))
            discount_paise = (bill_paise * discount_percent) // 100

        platform_fee_paise = 2000 # Flat ₹20 platform convenience fee earned by you!
        tax_inclusive = venue.get("taxInclusive", True)
        gst_pct = int(venue.get("gstPercent", 5))
        net_after_discount = max(0, bill_paise - discount_paise)
        gst_paise = 0 if tax_inclusive else (net_after_discount * gst_pct) // 100
        payable_paise = net_after_discount + gst_paise + platform_fee_paise
        cafe_payout_paise = net_after_discount + gst_paise
        net_savings_paise = max(0, discount_paise - platform_fee_paise)

        order_id = f"ORDER-{str(uuid.uuid4())[:8].upper()}"

        self.send_json_response({
            "success": True,
            "orderId": order_id,
            "venueId": venue_id,
            "venueName": venue["name"],
            "billPaise": bill_paise,
            "discountPercent": discount_percent,
            "discountPaise": discount_paise,
            "taxInclusive": tax_inclusive,
            "gstPercent": gst_pct,
            "gstPaise": gst_paise,
            "platformFeePaise": platform_fee_paise,
            "payablePaise": payable_paise,
            "cafePayoutPaise": cafe_payout_paise,
            "netSavingsPaise": net_savings_paise,
            "partySize": party_size,
            "partyType": party_type,
            "currency": "INR"
        })

    def handle_payment_verify(self):
        body = self.read_json()
        idem_key = (self.headers.get("Idempotency-Key") or body.get("idempotencyKey") or body.get("orderId") or "").strip()

        venue_id = str(body.get("venueId") or "").strip()
        order_id = body.get("orderId")
        payable_paise = max(0, int(body.get("payablePaise", 0)))
        discount_paise = max(0, int(body.get("discountPaise", 0)))
        platform_fee_paise = max(0, int(body.get("platformFeePaise", 2000)))
        payment_method = str(body.get("paymentMethod") or "upi_gpay").strip()
        guest_name = str(body.get("guestName") or "DineDynamic Guest").strip()[:80]
        party_size = max(1, min(20, int(body.get("partySize", 2))))
        party_type = str(body.get("partyType") or "Couple").strip()[:40]

        # Kitchen Head-Start and Pre-Order options
        items = body.get("items", [])
        is_kitchen_prep = bool(body.get("isKitchenPrep", False))
        enforce_table_gate = bool(body.get("enforceTableGate", False))
        reservation_id = str(body.get("reservationId") or "").strip()
        deposit_percent = max(1, min(100, int(body.get("depositPercent", 50 if is_kitchen_prep else 100))))
        deposit_paise = max(0, int(body.get("depositPaise", payable_paise)))
        balance_paise = max(0, int(body.get("balancePaise", 0)))
        final_total_paise = max(0, int(body.get("finalTotalPaise", payable_paise)))
        prep_status = "pending_arrival" if is_kitchen_prep else None

        data = load_data()
        if is_kitchen_prep and enforce_table_gate:
            if deposit_percent not in (50, 100):
                self.send_json_response({
                    "success": False,
                    "error": "INVALID_PREORDER_DEPOSIT",
                    "message": "Pre-order requires 50% advance or 100% full payment."
                }, status=400)
                return
            matched_res = next(
                (r for r in data.get("reservations", [])
                 if r.get("id") == reservation_id
                 and r.get("venueId") == venue_id
                 and r.get("status") in ("held", "confirmed", "paid_confirmed")),
                None
            )
            if not matched_res:
                self.send_json_response({
                    "success": False,
                    "error": "TABLE_BOOKING_REQUIRED",
                    "message": "Please book or hold a table before confirming a pre-order."
                }, status=400)
                return
        if idem_key and f"pay:{idem_key}" in data.get("idempotency", {}):
            self.send_json_response(data["idempotency"][f"pay:{idem_key}"])
            return
        now = time.time()
        txn_id = f"TXN-DD-{int(now * 1000) % 1000000:06d}"
        check_in_otp = str(secrets.randbelow(9000) + 1000)

        # Server-side price verification when menu items are supplied
        venue_obj = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if items and venue_obj:
            menu_lookup = {m.get("name", "").lower(): int(m.get("pricePaise", 0)) for m in venue_obj.get("menu", [])}
            srv_sub = 0
            for it in items:
                it_name = str(it.get("name", "")).strip().lower()
                qty = max(1, int(it.get("qty", 1)))
                if it_name in menu_lookup:
                    srv_sub += menu_lookup[it_name] * qty
            if srv_sub > 0:
                disc_cfg = get_effective_discount(venue_obj)
                discount_paise = (srv_sub * int(disc_cfg.get("discountPercent", 15))) // 100 if (disc_cfg.get("enabled", True) and srv_sub >= disc_cfg.get("minSpendPaise", 0)) else 0
                net_sub = max(0, srv_sub - discount_paise)
                gst_paise = 0 if bool(venue_obj.get("taxInclusive", True)) else math.ceil(net_sub * int(venue_obj.get("gstPercent", 5)) / 100)
                final_total_paise = net_sub + gst_paise + platform_fee_paise
                deposit_paise = (final_total_paise * deposit_percent) // 100
                balance_paise = final_total_paise - deposit_paise
                payable_paise = deposit_paise

        # Dynamic table assignment
        active_holds = [r for r in data.get("reservations", []) if r.get("venueId") == venue_id and r.get("status") in ["held", "confirmed", "paid_confirmed"]]
        table_num, table_name = assign_table(active_holds, party_size)

        venue_name = "Dehradun Cafe"
        for v in data["venues"]:
            if v["id"] == venue_id:
                venue_name = v["name"]
                break

        payment_record = {
            "id": txn_id,
            "orderId": order_id,
            "venueId": venue_id,
            "venueName": venue_name,
            "tableName": table_name,
            "tableNum": table_num,
            "guestName": guest_name,
            "partySize": party_size,
            "partyType": party_type,
            "payablePaise": payable_paise,
            "depositPaise": deposit_paise,
            "balancePaise": balance_paise,
            "finalTotalPaise": final_total_paise,
            "discountPaise": discount_paise,
            "platformFeePaise": platform_fee_paise,
            "cafePayoutPaise": payable_paise - platform_fee_paise,
            "paymentMethod": payment_method,
            "isKitchenPrep": is_kitchen_prep,
            "prepStatus": prep_status,
            "status": "PAID",
            "checkInOtp": check_in_otp,
            "createdAt": now
        }

        if "payments" not in data:
            data["payments"] = []
        data["payments"].append(payment_record)

        # Also register as confirmed reservation
        reservation = {
            "id": str(uuid.uuid4()),
            "venueId": venue_id,
            "venueName": venue_name,
            "guestName": guest_name,
            "partySize": party_size,
            "partyType": party_type,
            "tableNum": table_num,
            "tableName": table_name,
            "holdId": order_id,
            "checkInOtp": check_in_otp,
            "status": "paid_confirmed",
            "createdAt": now,
            "expiresAt": now + 7200, # 2 hours confirmed window
            "platformFeePaise": platform_fee_paise,
            "totalPaidPaise": deposit_paise,
            "depositPaise": deposit_paise,
            "balancePaise": balance_paise,
            "finalTotalPaise": final_total_paise,
            "depositPercent": deposit_percent,
            "isKitchenPrep": is_kitchen_prep,
            "prepStatus": prep_status,
            "orderItems": items,
            "paymentMethod": payment_method,
            "txnId": txn_id
        }
        data["reservations"].append(reservation)
        resp_payload = {
            "success": True,
            "txnId": txn_id,
            "checkInOtp": check_in_otp,
            "tableName": table_name,
            "status": "PAID",
            "message": "Payment Confirmed! Show OTP at cafe counter to redeem your discount.",
            "paymentRecord": payment_record,
            "reservation": reservation
        }
        if idem_key:
            data.setdefault("idempotency", {})[f"pay:{idem_key}"] = resp_payload
        log_audit_event(data, "PAYMENT_VERIFIED", "guest", guest_name, txn_id, {"venueId": venue_id, "orderId": order_id, "depositPaise": deposit_paise})
        save_data(data)

        self.send_json_response(resp_payload)

    # ---------------------------------------------------------------------------
    # POST-PAYMENT FRIEND BILL SPLIT & NOTIFICATIONS
    # ---------------------------------------------------------------------------
    def handle_payment_webhook(self):
        raw_len = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(raw_len) if raw_len > 0 else b"{}"
        sig = self.headers.get("X-Razorpay-Signature", "").strip()
        secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "dd-webhook-test-secret")
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

        if not sig or not hmac.compare_digest(sig, expected):
            self.send_json_response({"success": False, "error": "INVALID_WEBHOOK_SIGNATURE"}, status=401)
            return

        payload = json.loads(raw_body.decode("utf-8"))
        event_id = str(payload.get("eventId") or "").strip()
        event_type = str(payload.get("event") or "").strip()
        order_id = str(payload.get("orderId") or "").strip()
        split_id = str(payload.get("splitId") or "").strip()
        participant_id = str(payload.get("participantId") or "").strip()

        data = load_data()
        if event_id and f"wh:{event_id}" in data.get("idempotency", {}):
            self.send_json_response(data["idempotency"][f"wh:{event_id}"])
            return

        if event_type == "payment.captured":
            if split_id and participant_id:
                for sp in data.get("splits", []):
                    if sp.get("splitId") == split_id:
                        for pt in sp.get("participants", []):
                            if pt.get("id") == participant_id:
                                pt["status"] = "paid"
                                pt["paidAt"] = time.time()
            for pay in data.get("payments", []):
                if pay.get("orderId") == order_id:
                    pay["webhookVerified"] = True
                    pay["status"] = "PAID"
            log_audit_event(data, "WEBHOOK_PAYMENT_CAPTURED", "gateway", "razorpay", order_id or split_id, {"eventId": event_id})
        elif event_type == "payment.failed":
            for pay in data.get("payments", []):
                if pay.get("orderId") == order_id:
                    pay["status"] = "FAILED"
            log_audit_event(data, "WEBHOOK_PAYMENT_FAILED", "gateway", "razorpay", order_id or split_id, {"eventId": event_id})

        resp = {"success": True, "event": event_type, "duplicate": False}
        if event_id:
            data.setdefault("idempotency", {})[f"wh:{event_id}"] = {**resp, "duplicate": True}
        save_data(data)
        self.send_json_response(resp)

    def handle_create_split(self):
        body = self.read_json()
        order_id = body.get("orderId", f"ORDER-{uuid.uuid4().hex[:6].upper()}")
        txn_id = body.get("txnId", "")
        venue_id = body.get("venueId", "")
        venue_name = body.get("venueName", "DineDynamic Cafe")
        payer_name = (body.get("payerName") or "Your Friend").strip()
        payer_phone = (body.get("payerPhone") or "").strip()
        total_paise = int(body.get("totalPaise", 0))
        split_mode = body.get("splitMode", "equal")
        include_payer = bool(body.get("includePayer", True))
        friends_input = body.get("friends", [])

        if total_paise <= 0:
            self.send_json_response({"success": False, "error": "INVALID_TOTAL: Total amount must be greater than ₹0."}, status=400)
            return
        if not friends_input:
            self.send_json_response({"success": False, "error": "NO_FRIENDS: Add at least one friend to split the bill."}, status=400)
            return

        # Normalize & validate friend entries
        cleaned_friends = []
        for idx, f in enumerate(friends_input):
            name = (f.get("name") or f"Friend {idx + 1}").strip()
            raw_phone = re.sub(r"[^\d+]", "", str(f.get("phone", "")))
            bare = raw_phone.replace("+", "")
            if len(bare) < 10:
                self.send_json_response({"success": False, "error": f"INVALID_FRIEND_PHONE: Enter a valid 10-digit mobile number for {name}."}, status=400)
                return
            norm_phone = f"+91{bare}" if len(bare) == 10 else (f"+{bare}" if not raw_phone.startswith("+") else raw_phone)
            cleaned_friends.append({
                "name": name,
                "phone": norm_phone,
                "sharePaise": int(f.get("sharePaise", 0)),
                "items": f.get("items", [])
            })

        # Compute exact paise shares across 3 modes: equal | item_wise | custom
        if split_mode == "equal":
            total_people = len(cleaned_friends) + (1 if include_payer else 0)
            base = total_paise // total_people
            rem = total_paise % total_people
            payer_share_paise = 0
            offset = 0
            if include_payer:
                payer_share_paise = base + (1 if rem > 0 else 0)
                offset = 1
            for i, cf in enumerate(cleaned_friends):
                cf["sharePaise"] = base + (1 if (i + offset) < rem else 0)
        elif split_mode == "item_wise":
            for cf in cleaned_friends:
                if cf["items"]:
                    cf["sharePaise"] = sum(max(1, int(it.get("qty", 1))) * int(it.get("pricePaise", 0)) for it in cf["items"])
            friends_sum = sum(cf["sharePaise"] for cf in cleaned_friends)
            payer_share_paise = max(0, total_paise - friends_sum) if include_payer else 0
            if friends_sum + payer_share_paise != total_paise or any(cf["sharePaise"] <= 0 for cf in cleaned_friends):
                self.send_json_response({"success": False, "error": "ITEM_SHARE_MISMATCH: Selected friend items must be positive and not exceed the bill total."}, status=400)
                return
        else:
            friends_sum = sum(cf["sharePaise"] for cf in cleaned_friends)
            payer_share_paise = max(0, total_paise - friends_sum) if include_payer else 0
            if friends_sum + payer_share_paise != total_paise or any(cf["sharePaise"] <= 0 for cf in cleaned_friends):
                self.send_json_response({"success": False, "error": "SHARE_MISMATCH: Friend shares must be positive and match the bill total."}, status=400)
                return

        split_id = f"SPL-{uuid.uuid4().hex[:8].upper()}"
        now = time.time()
        participants = []

        for cf in cleaned_friends:
            share_str = f"{cf['sharePaise'] / 100:.2f}"
            msg_text = (
                f"Hi {cf['name']}, {payer_name} paid ₹{total_paise / 100:.2f} at {venue_name}. "
                f"Your share is ₹{share_str}. View & settle: http://{LOCAL_HOST}:{PORT}/?split={split_id}"
            )
            sms_res = send_split_notification_sms(cf["phone"], msg_text)
            wa_digits = re.sub(r"\D", "", cf["phone"])
            wa_url = f"https://wa.me/{wa_digits}?text={urllib.parse.quote(msg_text)}"

            participants.append({
                "id": f"pt-{uuid.uuid4().hex[:6]}",
                "name": cf["name"],
                "phone": cf["phone"],
                "sharePaise": cf["sharePaise"],
                "shareFormatted": share_str,
                "status": "pending",
                "notifiedVia": ["in_app", sms_res["method"]] if sms_res["delivered"] else ["in_app", "whatsapp_ready"],
                "smsDelivered": sms_res["delivered"],
                "smsDetail": sms_res["detail"],
                "whatsappUrl": wa_url,
                "notifiedAt": now,
                "paidAt": None
            })

        split_record = {
            "splitId": split_id,
            "orderId": order_id,
            "txnId": txn_id,
            "venueId": venue_id,
            "venueName": venue_name,
            "payerName": payer_name,
            "payerPhone": payer_phone,
            "totalPaise": total_paise,
            "payerSharePaise": payer_share_paise,
            "splitMode": split_mode,
            "includePayer": include_payer,
            "participants": participants,
            "createdAt": now
        }

        data = load_data()
        data.setdefault("splits", []).append(split_record)
        save_data(data)

        self.send_json_response({
            "success": True,
            "split": split_record,
            "splitLink": f"http://{LOCAL_HOST}:{PORT}/?split={split_id}",
            "message": f"Bill split created! {len(participants)} friend(s) notified."
        })

    def handle_get_split_status(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        split_id = params.get("splitId", [""])[0].strip()
        phone_param = params.get("phone", [""])[0].strip()
        data = load_data()
        splits = data.get("splits", [])

        if split_id:
            match = next((s for s in splits if s.get("splitId") == split_id), None)
            if not match:
                self.send_json_response({"success": False, "error": "SPLIT_NOT_FOUND"}, status=404)
                return
            self.send_json_response({"success": True, "split": match})
            return

        # Otherwise return pending/recent split requests matching phone (param or logged-in user)
        target_phone = phone_param
        if not target_phone:
            session = self.get_authenticated_session()
            if session:
                user = next((u for u in data.get("users", []) if u["id"] == session["userId"]), None)
                if user:
                    target_phone = user.get("phone", "")

        bare_target = re.sub(r"\D", "", target_phone)[-10:] if target_phone else ""
        pending_requests = []
        if bare_target:
            for s in reversed(splits):
                for p in s.get("participants", []):
                    if re.sub(r"\D", "", p.get("phone", ""))[-10:] == bare_target and p.get("status") == "pending":
                        pending_requests.append({
                            "splitId": s["splitId"],
                            "venueName": s["venueName"],
                            "payerName": s["payerName"],
                            "totalPaise": s["totalPaise"],
                            "participant": p,
                            "createdAt": s["createdAt"]
                        })

        self.send_json_response({"success": True, "pendingRequests": pending_requests})

    def handle_mark_split_paid(self):
        body = self.read_json()
        split_id = body.get("splitId", "").strip()
        participant_id = body.get("participantId", "").strip()

        data = load_data()
        target_split = next((s for s in data.get("splits", []) if s.get("splitId") == split_id), None)
        if not target_split:
            self.send_json_response({"success": False, "error": "SPLIT_NOT_FOUND"}, status=404)
            return

        target_p = next((p for p in target_split.get("participants", []) if p.get("id") == participant_id), None)
        if not target_p:
            self.send_json_response({"success": False, "error": "PARTICIPANT_NOT_FOUND"}, status=404)
            return

        target_p["status"] = "paid"
        target_p["paidAt"] = time.time()
        save_data(data)

        self.send_json_response({
            "success": True,
            "split": target_split,
            "message": f"{target_p['name']} marked as Paid (₹{target_p['shareFormatted']})!"
        })

    def handle_owner_update_discount(self):
        body = self.read_json()

        venue_id = body.get("venueId")
        owner_secret = body.get("ownerSecret")
        enabled = bool(body.get("enabled", True))
        discount_percent = int(body.get("discountPercent", 15))
        min_spend_paise = int(body.get("minSpendPaise", 20000))

        data = load_data()
        venue = next((v for v in data["venues"] if v["id"] == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        session = self.get_authenticated_session()
        is_authenticated_owner = session and session.get("role") == "owner" and session.get("linkedVenueId") == venue_id

        if not is_authenticated_owner and venue.get("ownerSecret") and venue.get("ownerSecret") != owner_secret:
            self.send_json_response({"success": False, "error": "UNAUTHORIZED_OWNER"}, status=403)
            return

        venue["discountConfig"] = {
            "enabled": enabled,
            "discountPercent": discount_percent,
            "minSpendPaise": min_spend_paise,
            "sponsoredBy": "cafe"
        }
        save_data(data)

        self.send_json_response({
            "success": True,
            "message": "Discount promotion settings updated successfully!",
            "discountConfig": venue["discountConfig"]
        })

    # ---------------------------------------------------------------------------
    # AUTHENTICATION & ZERO-LEAK USER MANAGEMENT
    # ---------------------------------------------------------------------------
    def handle_auth_me(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": True, "authenticated": False, "user": None})
            return

        data = load_data()
        user = next((u for u in data.get("users", []) if u["id"] == session["userId"]), None)
        if not user:
            self.send_json_response({"success": True, "authenticated": False, "user": None})
            return

        self.send_json_response({
            "success": True,
            "authenticated": True,
            "user": sanitize_user(user)
        })

    def handle_auth_smtp_status(self):
        try:
            data = load_data()
        except Exception:
            data = {}
        smtp_cfg = data.get("smtpConfig", {})
        smtp_user = os.environ.get("GMAIL_SMTP_USER") or smtp_cfg.get("user")
        smtp_pass = os.environ.get("GMAIL_SMTP_PASS") or smtp_cfg.get("pass")
        is_configured = bool(smtp_user and smtp_pass)
        masked_user = ""
        if smtp_user and "@" in smtp_user:
            parts = smtp_user.split("@")
            masked_user = parts[0][:2] + "***@" + parts[1]

        sms_configured = bool(
            os.environ.get("FAST2SMS_API_KEY", "").strip()
            or (os.environ.get("TWILIO_ACCOUNT_SID", "").strip() and os.environ.get("TWILIO_AUTH_TOKEN", "").strip())
        )

        self.send_json_response({
            "success": True,
            "configured": is_configured,
            "smsConfigured": sms_configured,
            "liveAuthMode": LIVE_AUTH_MODE,
            "user": masked_user,
            "host": os.environ.get("GMAIL_SMTP_HOST", "smtp.gmail.com"),
            "port": int(os.environ.get("GMAIL_SMTP_PORT", 587))
        })

    def handle_auth_configure_smtp(self):
        body = self.read_json()
        user = body.get("user", "").strip().lower()
        password = body.get("pass", "").strip().replace(" ", "")
        host = body.get("host", "smtp.gmail.com").strip()
        port = int(body.get("port", 587))

        if not user or not password:
            self.send_json_response({"success": False, "error": "MISSING_CREDENTIALS: Gmail address and App Password are required."}, status=400)
            return

        # Immediate test connection to verify credentials
        try:
            with smtplib.SMTP(host, port, timeout=8) as server:
                server.starttls()
                server.login(user, password)
        except Exception as e:
            self.send_json_response({
                "success": False, 
                "error": f"SMTP_AUTH_FAILED: Google rejected login ({str(e)}). Please ensure 2-step verification is active and enter the 16-character App Password generated at myaccount.google.com/apppasswords."
            }, status=400)
            return

        data = load_data()
        data["smtpConfig"] = {
            "user": user,
            "pass": password,
            "host": host,
            "port": port,
            "configuredAt": time.time()
        }
        save_data(data)

        parts = user.split("@")
        masked = parts[0][:2] + "***@" + parts[1]
        self.send_json_response({
            "success": True,
            "message": f"Gmail SMTP verified and connected! Real login emails will now be delivered from {masked}.",
            "configured": True,
            "user": masked
        })

    def handle_auth_send_otp(self):
        body = self.read_json()
        raw_identifier = body.get("identifier") or body.get("email") or body.get("target") or body.get("phone", "")
        raw_identifier = str(raw_identifier).strip()
        role = body.get("role", "user")
        venue_id = body.get("venueId", None)

        if not raw_identifier:
            self.send_json_response({"success": False, "error": "MISSING_IDENTIFIER: Please enter your Gmail address or mobile number."}, status=400)
            return

        is_email = "@" in raw_identifier
        data = load_data()
        now = time.time()
        otps = data.setdefault("otps", {})

        if is_email:
            email = raw_identifier.lower()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                self.send_json_response({"success": False, "error": "INVALID_EMAIL: Please enter a valid email address (e.g. yourname@gmail.com)."}, status=400)
                return
            target_key = email
            channel = "email"
        else:
            phone_digits = re.sub(r"[^\d+]", "", raw_identifier)
            bare = phone_digits.replace("+", "")
            if len(bare) < 10:
                self.send_json_response({"success": False, "error": "INVALID_PHONE: Please provide a valid 10-digit mobile number."}, status=400)
                return
            if len(bare) == 10:
                target_key = f"+91{bare}"
            else:
                target_key = f"+{bare}" if not phone_digits.startswith("+") else phone_digits
            channel = "phone"

        # Rate limiting: minimum 10 seconds between OTP requests per target
        if target_key in otps:
            last_sent = otps[target_key].get("lastSent", 0)
            if now - last_sent < 10:
                self.send_json_response({"success": False, "error": "RATE_LIMITED: Please wait 10 seconds before requesting another code."}, status=429)
                return

        raw_code = f"{secrets.randbelow(900000) + 100000:06d}"
        otps[target_key] = {
            "hash": hash_password(raw_code),
            "channel": channel,
            "role": role,
            "venueId": venue_id,
            "expiresAt": now + 300, # 5 minutes TTL
            "attempts": 0,
            "lastSent": now
        }
        save_data(data)

        # Dispatch real email or SMS
        if channel == "email":
            dispatch_info = send_real_email_otp(target_key, raw_code)
        else:
            dispatch_info = send_real_sms_otp(target_key, raw_code)

        delivered = bool(dispatch_info.get("delivered", False))

        # In LIVE_AUTH_MODE, never expose OTP on the website if delivery failed/unconfigured
        if LIVE_AUTH_MODE and not delivered:
            otps.pop(target_key, None)
            save_data(data)
            err_code = "SMTP_NOT_CONFIGURED" if channel == "email" else "SMS_NOT_CONFIGURED"
            hint = (
                "Add GMAIL_SMTP_USER and GMAIL_SMTP_PASS in .env (or configure in Developer tab) to send real Gmail OTPs."
                if channel == "email"
                else "Add FAST2SMS_API_KEY or TWILIO_* in .env for real SMS, or use Gmail / Email OTP."
            )
            self.send_json_response({
                "success": False,
                "error": f"{err_code}: {dispatch_info.get('detail', '')} {hint}".strip()
            }, status=503)
            return

        response_payload = {
            "success": True,
            "channel": channel,
            "target": target_key,
            "expiresInSeconds": 300,
            "delivered": delivered,
            "method": dispatch_info.get("method"),
            "detail": dispatch_info.get("detail"),
            "message": f"Verification code sent to {target_key}."
        }
        # Only include sandbox code when explicitly in non-live test mode
        if not LIVE_AUTH_MODE and not delivered:
            response_payload["demoCode"] = raw_code

        self.send_json_response(response_payload)

    def handle_auth_verify_otp(self):
        body = self.read_json()
        raw_identifier = body.get("identifier") or body.get("email") or body.get("target") or body.get("phone", "")
        raw_identifier = str(raw_identifier).strip()
        otp = body.get("otp", "").strip()
        name = body.get("name", "").strip()
        role = body.get("role", "user")
        venue_id = body.get("venueId", None)

        if not raw_identifier:
            self.send_json_response({"success": False, "error": "MISSING_IDENTIFIER: Please enter your email or phone number."}, status=400)
            return

        is_email = "@" in raw_identifier
        if is_email:
            target_key = raw_identifier.lower()
            channel = "email"
        else:
            phone_digits = re.sub(r"[^\d+]", "", raw_identifier)
            bare = phone_digits.replace("+", "")
            if len(bare) == 10:
                target_key = f"+91{bare}"
            else:
                target_key = f"+{bare}" if not phone_digits.startswith("+") else phone_digits
            channel = "phone"

        data = load_data()
        now = time.time()
        otps = data.setdefault("otps", {})

        matched_key = None
        if target_key in otps:
            matched_key = target_key
        elif not is_email:
            bare = re.sub(r"\D", "", target_key)
            for k in otps:
                if re.sub(r"\D", "", k) == bare:
                    matched_key = k
                    break

        if not matched_key:
            self.send_json_response({"success": False, "error": "OTP_NOT_FOUND: No active verification code found for this account. Please request a new code."}, status=400)
            return

        otp_record = otps[matched_key]
        if now > otp_record.get("expiresAt", 0):
            otps.pop(matched_key, None)
            save_data(data)
            self.send_json_response({"success": False, "error": "OTP_EXPIRED: Code has expired. Please request a new code."}, status=400)
            return

        otp_record["attempts"] = otp_record.get("attempts", 0) + 1
        if otp_record["attempts"] > 5:
            otps.pop(matched_key, None)
            save_data(data)
            self.send_json_response({"success": False, "error": "MAX_ATTEMPTS: Too many invalid attempts. Request a new OTP."}, status=429)
            return

        if not verify_password(otp_record["hash"], otp):
            save_data(data)
            self.send_json_response({"success": False, "error": "INVALID_OTP: The verification code entered is incorrect."}, status=400)
            return

        # OTP verified! Consume OTP
        otps.pop(matched_key, None)

        # Look up or register user
        users = data.setdefault("users", [])
        user = None
        if channel == "email":
            user = next((u for u in users if u.get("email") == target_key), None)
            if not user:
                user = {
                    "id": f"usr-{uuid.uuid4().hex[:8]}",
                    "name": name or target_key.split("@")[0].replace(".", " ").title(),
                    "email": target_key,
                    "phone": "",
                    "role": role,
                    "linkedVenueId": venue_id if role == "owner" else None,
                    "provider": "gmail_otp",
                    "createdAt": now,
                    "lastLoginAt": now
                }
                users.append(user)
        else:
            user = next((u for u in users if u.get("phone") and re.sub(r"\D", "", u.get("phone")) == re.sub(r"\D", "", target_key)), None)
            if not user:
                user = {
                    "id": f"usr-{uuid.uuid4().hex[:8]}",
                    "name": name or f"Diner {target_key[-4:]}",
                    "email": "",
                    "phone": target_key,
                    "role": role,
                    "linkedVenueId": venue_id if role == "owner" else None,
                    "provider": "phone_otp",
                    "createdAt": now,
                    "lastLoginAt": now
                }
                users.append(user)

        user["lastLoginAt"] = now
        if name and (not user.get("name") or user.get("name").startswith("Diner")):
            user["name"] = name
        if role == "owner" and venue_id:
            user["role"] = "owner"
            user["linkedVenueId"] = venue_id

        # Issue cryptographically signed token
        token = generate_session_token(user["id"], user["role"])
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": user["id"],
            "role": user["role"],
            "linkedVenueId": user.get("linkedVenueId"),
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(user),
            "message": f"Welcome, {user['name']}!"
        }, set_cookie=cookie)

    def handle_auth_oauth(self):
        body = self.read_json()
        provider = body.get("provider", "google") # "google" or "facebook"
        email = body.get("email", "").strip().lower()
        name = body.get("name", "").strip()
        avatar_url = body.get("avatarUrl", "").strip()
        provider_id = body.get("providerId", "").strip()
        role = body.get("role", "user")
        venue_id = body.get("venueId", None)

        if not email and not provider_id:
            self.send_json_response({"success": False, "error": "MISSING_IDENTITY: Email or social provider ID is required."}, status=400)
            return

        data = load_data()
        now = time.time()
        users = data.setdefault("users", [])

        user = None
        if email:
            user = next((u for u in users if u.get("email") == email), None)
        if not user and provider_id:
            user = next((u for u in users if u.get("providerId") == provider_id and u.get("provider") == provider), None)

        if not user:
            user = {
                "id": f"usr-{uuid.uuid4().hex[:8]}",
                "name": name or (email.split("@")[0] if email else f"{provider.capitalize()} User"),
                "email": email,
                "phone": "",
                "avatarUrl": avatar_url,
                "provider": provider,
                "providerId": provider_id,
                "role": role,
                "linkedVenueId": venue_id if role == "owner" else None,
                "createdAt": now,
                "lastLoginAt": now
            }
            users.append(user)
        else:
            user["lastLoginAt"] = now
            if name:
                user["name"] = name
            if avatar_url:
                user["avatarUrl"] = avatar_url
            if role == "owner" and venue_id:
                user["role"] = "owner"
                user["linkedVenueId"] = venue_id

        token = generate_session_token(user["id"], user["role"])
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": user["id"],
            "role": user["role"],
            "linkedVenueId": user.get("linkedVenueId"),
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(user),
            "message": f"Successfully authenticated via {provider.capitalize()}!"
        }, set_cookie=cookie)

    def handle_auth_login_password(self):
        body = self.read_json()
        email = body.get("email", "").strip().lower()
        password = body.get("password", "")

        if not email or not password:
            self.send_json_response({"success": False, "error": "MISSING_FIELDS: Email and password are required."}, status=400)
            return

        data = load_data()
        users = data.get("users", [])
        user = next((u for u in users if u.get("email") == email), None)

        if not user or not user.get("passwordHash"):
            self.send_json_response({"success": False, "error": "INVALID_CREDENTIALS: Email or password incorrect."}, status=401)
            return

        if not verify_password(user["passwordHash"], password):
            self.send_json_response({"success": False, "error": "INVALID_CREDENTIALS: Email or password incorrect."}, status=401)
            return

        now = time.time()
        user["lastLoginAt"] = now
        token = generate_session_token(user["id"], user["role"])
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": user["id"],
            "role": user["role"],
            "linkedVenueId": user.get("linkedVenueId"),
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(user),
            "message": f"Welcome back, {user['name']}!"
        }, set_cookie=cookie)

    def handle_auth_reset_password(self):
        session = self.get_authenticated_session()
        if not session:
            self.send_json_response({"success": False, "error": "AUTH_REQUIRED: Verify your 6-digit email code first."}, status=401)
            return
        body = self.read_json()
        new_pw = body.get("newPassword") or body.get("password") or ""
        if len(new_pw) < 6:
            self.send_json_response({"success": False, "error": "INVALID_PASSWORD: Password must be at least 6 characters."}, status=400)
            return
        data = load_data()
        user = next((u for u in data.get("users", []) if u.get("id") == session.get("userId")), None)
        if not user:
            self.send_json_response({"success": False, "error": "USER_NOT_FOUND"}, status=404)
            return
        user["passwordHash"] = hash_password(new_pw)
        save_data(data)
        self.send_json_response({"success": True, "message": "Password updated successfully."})

    def handle_auth_register_password(self):
        body = self.read_json()
        email = body.get("email", "").strip().lower()
        password = body.get("password", "")
        name = body.get("name", "").strip()
        role = body.get("role", "user")
        venue_id = body.get("venueId", None)

        if not email or not password or len(password) < 6:
            self.send_json_response({"success": False, "error": "INVALID_INPUT: Email required and password must be at least 6 characters."}, status=400)
            return

        data = load_data()
        users = data.setdefault("users", [])
        if any(u.get("email") == email for u in users):
            self.send_json_response({"success": False, "error": "EMAIL_EXISTS: An account with this email already exists."}, status=409)
            return

        now = time.time()
        user = {
            "id": f"usr-{uuid.uuid4().hex[:8]}",
            "name": name or email.split("@")[0],
            "email": email,
            "phone": "",
            "passwordHash": hash_password(password),
            "role": role,
            "linkedVenueId": venue_id if role == "owner" else None,
            "provider": "email",
            "createdAt": now,
            "lastLoginAt": now
        }
        users.append(user)

        token = generate_session_token(user["id"], user["role"])
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": user["id"],
            "role": user["role"],
            "linkedVenueId": user.get("linkedVenueId"),
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(user),
            "message": f"Account created! Welcome, {user['name']}."
        }, set_cookie=cookie)

    def handle_auth_logout(self):
        session = self.get_authenticated_session()
        data = load_data()
        if session:
            auth_header = self.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                data.get("sessions", {}).pop(auth_header[7:].strip(), None)
            cookie_header = self.headers.get("Cookie", "")
            if "session_token=" in cookie_header:
                match = re.search(r"session_token=([^;]+)", cookie_header)
                if match:
                    data.get("sessions", {}).pop(match.group(1).strip(), None)
            save_data(data)

        cookie = "session_token=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly"
        self.send_json_response({"success": True, "message": "Logged out successfully."}, set_cookie=cookie)

    def handle_auth_demo_login(self):
        """One-click demo sign-in for Student (all cafes visited, flights connected, full passport) or Owner."""
        body = self.read_json()
        role = (body.get("role") or "student").strip().lower()
        requested_venue_id = (body.get("venueId") or "").strip()

        now = time.time()
        data = load_data()
        users = data.setdefault("users", [])
        venues = [v for v in data.get("venues", []) if v.get("isApproved", True) is not False]

        if role == "owner":
            linked_vid = requested_venue_id or (venues[0]["id"] if venues else "venue-1")
            linked_v = next((v for v in venues if v.get("id") == linked_vid), venues[0] if venues else {})
            user = next((u for u in users if u.get("id") == "usr-demo-owner"), None)
            if not user:
                user = {
                    "id": "usr-demo-owner",
                    "name": f"{linked_v.get('name', 'Cafe')} Partner (Demo)",
                    "email": "owner.demo@dinedynamic.in",
                    "phone": "9811002233",
                    "role": "owner",
                    "linkedVenueId": linked_vid,
                    "provider": "demo",
                    "createdAt": now,
                    "lastLoginAt": now
                }
                users.append(user)
            else:
                user["linkedVenueId"] = linked_vid
                user["name"] = f"{linked_v.get('name', 'Cafe')} Partner (Demo)"
                user["lastLoginAt"] = now
        else:
            demo_uid = "usr-demo-student"
            demo_name = "Aarav Sharma (Demo Student)"
            demo_phone = "9876543210"
            user = next((u for u in users if u.get("id") == demo_uid), None)
            if not user:
                user = {
                    "id": demo_uid,
                    "name": demo_name,
                    "email": "student.demo@dinedynamic.in",
                    "phone": demo_phone,
                    "role": "user",
                    "linkedVenueId": None,
                    "provider": "demo",
                    "createdAt": now,
                    "lastLoginAt": now
                }
                users.append(user)
            else:
                user["lastLoginAt"] = now

            reservations = data.setdefault("reservations", [])
            payments = data.setdefault("payments", [])
            existing_res_ids = {r.get("id") for r in reservations}

            for idx, v in enumerate(venues):
                vid = v.get("id")
                if not vid:
                    continue
                res_id = f"res-demo-flight-{vid}"
                if res_id not in existing_res_ids:
                    menu = v.get("menu") or []
                    picked = []
                    for m in menu[:2]:
                        picked.append({
                            "id": m.get("id", f"item-{len(picked)+1}"),
                            "name": m.get("name", "Cafe Special"),
                            "qty": 1,
                            "pricePaise": int(m.get("pricePaise") or 12000)
                        })
                    if not picked:
                        picked = [{"id": "demo-item-1", "name": "House Signature Combo", "qty": 1, "pricePaise": 14000}]
                    total_paise = sum(it["pricePaise"] * it["qty"] for it in picked)
                    visit_ts = now - ((len(venues) - idx) * 4 * 86400)
                    hold_id = f"hold-demo-{vid}"
                    reservations.append({
                        "id": res_id,
                        "holdId": hold_id,
                        "userId": demo_uid,
                        "venueId": vid,
                        "venueName": v.get("name", "Cafe"),
                        "guestName": demo_name,
                        "phone": demo_phone,
                        "partySize": 2,
                        "tableId": f"T-0{(idx % 4) + 1}",
                        "seatingPreference": "Window Side",
                        "status": "seated",
                        "scheduledAt": visit_ts,
                        "seatedAt": visit_ts,
                        "createdAt": visit_ts - 3600,
                        "orderItems": picked,
                        "paidPaise": total_paise
                    })
                    payments.append({
                        "id": f"pay-demo-{vid}",
                        "holdId": hold_id,
                        "reservationId": res_id,
                        "venueId": vid,
                        "items": picked,
                        "totalPaidPaise": total_paise,
                        "status": "paid",
                        "createdAt": visit_ts
                    })

                reviews = v.setdefault("reviews", [])
                if not any(rv.get("guestName", "").strip().lower() == demo_name.lower() for rv in reviews):
                    reviews.append({
                        "id": f"rev-demo-{vid}",
                        "guestName": demo_name,
                        "rating": 5,
                        "comment": f"Loved the vibe and budget combo at {v.get('name', 'this cafe')}!",
                        "ownerReply": "Thank you for visiting! See you on your next flight.",
                        "verifiedDiner": True,
                        "createdAt": now - ((len(venues) - idx) * 3 * 86400)
                    })

        token = generate_session_token(user["id"], user["role"])
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": user["id"],
            "role": user["role"],
            "linkedVenueId": user.get("linkedVenueId"),
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(user),
            "message": f"Signed in as {user['name']}."
        }, set_cookie=cookie)

    def handle_auth_dev_login(self):
        """Developer Master Quick Login with full super-admin system privileges."""
        body = self.read_json()
        dev_key = body.get("devKey", "").strip() or self.headers.get("X-Dev-Key", "")

        if not dev_key or not secrets.compare_digest(dev_key, DEV_ADMIN_KEY):
            self.send_json_response({"success": False, "error": "UNAUTHORIZED_DEV_KEY: Master developer key is required."}, status=401)
            return

        now = time.time()
        data = load_data()
        users = data.setdefault("users", [])
        dev_user = next((u for u in users if u.get("role") == "dev"), None)

        if not dev_user:
            dev_user = {
                "id": "usr-lead-developer",
                "name": "Lead Developer",
                "email": "developer@dinedynamic.local",
                "phone": "+91 99999 00000",
                "role": "dev",
                "provider": "developer_key",
                "createdAt": now,
                "lastLoginAt": now
            }
            users.append(dev_user)
        else:
            dev_user["lastLoginAt"] = now

        token = generate_session_token(dev_user["id"], "dev")
        sessions = data.setdefault("sessions", {})
        sessions[token] = {
            "userId": dev_user["id"],
            "role": "dev",
            "expiresAt": now + 86400 * 30
        }
        save_data(data)

        cookie = f"session_token={token}; Path=/; Max-Age=2592000; SameSite=Lax; HttpOnly"
        self.send_json_response({
            "success": True,
            "token": token,
            "user": sanitize_user(dev_user),
            "message": "Welcome back, Lead Developer! Master system privileges active."
        }, set_cookie=cookie)

    # -------------------------------------------------------------------------
    # CELEBRATION, SPECIAL OCCASIONS & PRIVATE VENUE BOOKING ENGINE
    # -------------------------------------------------------------------------
    def handle_get_celebration_occasions(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        occasion_filter = params.get("occasion", [""])[0].strip()
        data = load_data()
        venues_summary = []
        for v in data.get("venues", []):
            cfg = get_venue_celebration_config(v)
            if not cfg["enabled"]:
                continue
            if occasion_filter and occasion_filter not in cfg["supportedOccasions"]:
                continue
            venues_summary.append({
                "id": v["id"],
                "name": v["name"],
                "hubArea": v.get("hubArea"),
                "coverImage": v.get("coverImage"),
                "maxGuestCapacity": cfg["maxGuestCapacity"],
                "supportedOccasions": cfg["supportedOccasions"],
                "supportedBookingTypes": cfg["supportedBookingTypes"],
                "photosCount": len(cfg["photos"]),
                "photos": cfg["photos"][:4],
                "privateSectionsCount": len(cfg["privateSections"]),
                "entireVenueEnabled": bool(cfg["entireVenue"].get("enabled", True)),
            })
        self.send_json_response({
            "success": True,
            "occasions": OCCASION_CATEGORIES,
            "venues": venues_summary
        })

    def handle_get_celebration_venue_config(self, parsed):
        from datetime import datetime
        params = urllib.parse.parse_qs(parsed.query)
        venue_id = params.get("venueId", [""])[0].strip()
        date_str = params.get("date", [""])[0].strip()
        time_str = params.get("time", [""])[0].strip()
        duration_hours = max(1, min(12, int(params.get("durationHours", [3])[0])))

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        cfg = get_venue_celebration_config(venue)

        # Annotate section availability for the requested date/time if provided
        booked_section_ids = set()
        entire_venue_conflict = False
        if date_str and time_str:
            try:
                req_start = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M").timestamp()
                req_end = req_start + duration_hours * 3600
                for c in data.get("celebrations", []):
                    if c.get("venueId") != venue_id or c.get("status") in ("cancelled", "refunded", "draft"):
                        continue
                    c_start = c.get("eventStartTs", 0)
                    c_end = c.get("eventEndTs", 0)
                    if c_start < req_end and req_start < c_end:
                        if c.get("bookingType") == "entire_venue":
                            entire_venue_conflict = True
                        elif c.get("bookingType") == "private_section" and c.get("sectionId"):
                            booked_section_ids.add(c["sectionId"])
            except ValueError:
                pass

        sections_out = []
        for s in cfg["privateSections"]:
            sections_out.append({
                **s,
                "isAvailableForSlot": bool(s.get("available", True)) and (not entire_venue_conflict) and (s["id"] not in booked_section_ids)
            })
        cfg["privateSections"] = sections_out
        cfg["entireVenue"]["isAvailableForSlot"] = bool(cfg["entireVenue"].get("enabled", True)) and (not entire_venue_conflict)

        self.send_json_response({
            "success": True,
            "venueId": venue_id,
            "venueName": venue["name"],
            "openTime": venue.get("openTime", "09:00"),
            "closeTime": venue.get("closeTime", "23:00"),
            "config": cfg
        })

    def handle_celebration_discover(self):
        from datetime import datetime, timedelta
        body = self.read_json()
        occasion = str(body.get("occasion") or "Birthday Celebration").strip()
        booking_type = str(body.get("bookingType") or "special_table").strip()
        event_date = str(body.get("eventDate") or (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")).strip()
        start_time = str(body.get("startTime") or "19:00").strip()
        duration_hours = max(1, min(12, int(body.get("durationHours") or 3)))
        guest_count = max(1, int(body.get("guestCount") or 2))
        req_decor = [str(x).strip() for x in (body.get("decorationIds") or []) if str(x).strip()]
        req_cakes = [str(x).strip() for x in (body.get("cakeIds") or []) if str(x).strip()]
        req_flowers = [str(x).strip() for x in (body.get("flowerIds") or []) if str(x).strip()]
        req_services = [str(x).strip() for x in (body.get("serviceIds") or []) if str(x).strip()]
        food_pkg_id = str(body.get("foodPackageId") or "").strip()
        sort_by = str(body.get("sortBy") or "lowest_price").strip()

        try:
            start_dt = datetime.strptime(f"{event_date} {start_time}", "%Y-%m-%d %H:%M")
            start_ts = start_dt.timestamp()
            end_ts = start_ts + duration_hours * 3600
        except ValueError:
            self.send_json_response({"success": False, "error": "INVALID_DATETIME"}, status=400)
            return

        req_start_mins = start_dt.hour * 60 + start_dt.minute
        req_end_mins = req_start_mins + duration_hours * 60

        data = load_data()
        now = time.time()
        expire_stale_holds(data.get("reservations", []), now)

        eligible = []
        rejection_reasons = {}
        alt_higher_cap = []
        alt_custom_quote = []
        alt_nearby = []

        for v in data.get("venues", []):
            vid = v["id"]
            cfg = get_venue_celebration_config(v)
            reasons = []

            if not cfg.get("enabled", True):
                reasons.append("Celebrations disabled")
            if occasion != "Custom Occasion" and occasion not in (cfg.get("supportedOccasions") or []):
                reasons.append(f"Does not offer {occasion}")
            if booking_type not in (cfg.get("supportedBookingTypes") or []):
                reasons.append(f"Does not support {booking_type.replace('_', ' ')}")
            if booking_type == "entire_venue" and not cfg.get("entireVenue", {}).get("enabled", True):
                reasons.append("Entire venue buyout disabled")

            # Operating hours check
            try:
                oh, om = [int(x) for x in v.get("openTime", "09:00").split(":")]
                ch, cm = [int(x) for x in v.get("closeTime", "23:00").split(":")]
                open_m, close_m = oh * 60 + om, ch * 60 + cm
                if close_m <= open_m:
                    close_m = 23 * 60
                if req_start_mins < open_m or req_end_mins > close_m:
                    reasons.append(f"Outside operating hours ({v.get('openTime', '09:00')}-{v.get('closeTime', '23:00')})")
            except Exception:
                pass

            if duration_hours < cfg.get("minEventHours", 1) or duration_hours > cfg.get("maxEventHours", 12):
                reasons.append(f"Duration must be {cfg.get('minEventHours', 1)}-{cfg.get('maxEventHours', 12)}h")

            # Overlapping celebrations check
            booked_section_ids = set()
            entire_conflict = False
            any_cel_overlap = False
            for c in data.get("celebrations", []):
                if c.get("venueId") != vid or c.get("status") in ("cancelled", "refunded", "draft"):
                    continue
                if c.get("eventStartTs", 0) < end_ts and start_ts < c.get("eventEndTs", 0):
                    any_cel_overlap = True
                    if c.get("bookingType") == "entire_venue":
                        entire_conflict = True
                    elif c.get("bookingType") == "private_section" and c.get("sectionId"):
                        booked_section_ids.add(c["sectionId"])

            if entire_conflict:
                reasons.append("Entire venue already booked for this time")
            if booking_type == "entire_venue" and any_cel_overlap:
                reasons.append("Overlaps an existing celebration event")

            # Capacity & specific inventory check
            avail_sections = []
            avail_seating = []
            free_tables_count = 0
            max_cap = int(cfg.get("maxGuestCapacity") or 28)
            affected_res = 0

            if booking_type == "special_table":
                overlaps = get_overlapping_reservations(data.get("reservations", []), vid, start_ts, duration_hours * 60, now)
                occ_ids = {r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}" for r in overlaps}
                tables = get_venue_tables(v)
                free_tables = [t for t in tables if not t.get("isBlocked") and t.get("capacity", 2) >= guest_count and t["tableId"] not in occ_ids]
                free_tables_count = len(free_tables)
                avail_seating = sorted(list({t["seatingCategory"] for t in free_tables}))
                max_table_cap = max([int(t.get("capacity", 2)) for t in tables if not t.get("isBlocked")] or [0])
                if guest_count > max_table_cap:
                    reasons.append(f"Max table capacity is {max_table_cap} guests")
                elif free_tables_count == 0:
                    reasons.append(f"No tables free for {guest_count} guests at {start_time}")
                max_cap = max_table_cap
            elif booking_type == "private_section":
                for s in (cfg.get("privateSections") or []):
                    if s.get("available", True) and s["id"] not in booked_section_ids and int(s.get("maxGuests") or 0) >= guest_count:
                        avail_sections.append(s)
                sec_max = max([int(s.get("maxGuests") or 0) for s in (cfg.get("privateSections") or [])] or [0])
                max_cap = sec_max
                if not avail_sections:
                    if guest_count > sec_max:
                        reasons.append(f"Max private section capacity is {sec_max} guests")
                    else:
                        reasons.append("All matching private sections are booked for this slot")
            elif booking_type == "entire_venue":
                ev_max = int(cfg.get("entireVenue", {}).get("maxGuests") or max_cap)
                max_cap = ev_max
                if guest_count > ev_max:
                    reasons.append(f"Max entire venue capacity is {ev_max} guests")
                overlaps = get_overlapping_reservations(data.get("reservations", []), vid, start_ts, duration_hours * 60, now)
                affected_res = len(overlaps)

            # Required add-ons check
            avail_decor_ids = {d["id"] for d in (cfg.get("decorations") or [])}
            avail_cake_ids = {c["id"] for c in (cfg.get("cakes") or [])}
            avail_flower_ids = {f["id"] for f in (cfg.get("flowers") or [])}
            avail_srv_ids = {s["id"] for s in (cfg.get("services") or [])}

            missing_decor = [x for x in req_decor if x not in avail_decor_ids]
            missing_cakes = [x for x in req_cakes if x not in avail_cake_ids]
            missing_flowers = [x for x in req_flowers if x not in avail_flower_ids]
            missing_srvs = [x for x in req_services if x not in avail_srv_ids]
            if missing_decor:
                reasons.append("Selected decoration not offered")
            if missing_cakes:
                reasons.append("Selected cake option not offered")
            if missing_flowers:
                reasons.append("Selected flower option not offered")
            if missing_srvs:
                reasons.append("Selected additional service not offered")

            if reasons:
                rejection_reasons[v["name"]] = reasons
                if max_cap >= guest_count:
                    alt_nearby.append({"id": vid, "name": v["name"], "hubArea": v.get("hubArea"), "maxGuestCapacity": max_cap, "reason": reasons[0]})
                if cfg.get("enabled", True) and max_cap > guest_count:
                    alt_higher_cap.append({"id": vid, "name": v["name"], "maxGuestCapacity": max_cap})
                if "Custom Occasion" in (cfg.get("supportedOccasions") or []):
                    alt_custom_quote.append({"id": vid, "name": v["name"], "hubArea": v.get("hubArea")})
                continue

            best_sec_id = avail_sections[0]["id"] if avail_sections else ""
            pricing = calculate_celebration_pricing(
                cfg, booking_type, best_sec_id, guest_count,
                req_decor, req_cakes, req_flowers, req_services, food_pkg_id
            )
            food_pkgs = cfg.get("foodPackages") or []
            min_pkg_paise = min([int(p.get("pricePerGuestPaise") or 0) for p in food_pkgs] or [0])

            badges = []
            if booking_type in ("entire_venue", "private_section"):
                badges.append("Restaurant Confirmation Required")
            if occasion == "Custom Occasion":
                badges.append("Custom Quotation Required")
            if (booking_type == "special_table" and free_tables_count <= 2) or (booking_type == "private_section" and len(avail_sections) == 1) or affected_res > 0:
                badges.append("Limited Availability")
            if not badges:
                badges.append("Fully Available")

            services_count = len(cfg.get("decorations") or []) + len(cfg.get("cakes") or []) + len(cfg.get("flowers") or []) + len(cfg.get("services") or [])
            eligible.append({
                "id": vid,
                "name": v["name"],
                "hubArea": v.get("hubArea", "Dehradun"),
                "address": v.get("address", ""),
                "coverImage": v.get("coverImage", ""),
                "distanceKm": float(v.get("distanceKm") or 3.5),
                "rating": float(v.get("verifiedRating") or 4.8),
                "maxGuestCapacity": max_cap,
                "bookingType": booking_type,
                "availableSeating": avail_seating,
                "availableSections": avail_sections,
                "freeTablesCount": free_tables_count,
                "availableSlot": f"{event_date} {start_time} ({duration_hours}h)",
                "decorationOptions": cfg.get("decorations") or [],
                "cakeOptions": cfg.get("cakes") or [],
                "flowerOptions": cfg.get("flowers") or [],
                "serviceOptions": cfg.get("services") or [],
                "foodPackages": food_pkgs,
                "servicesCount": services_count,
                "startingPackagePaise": min_pkg_paise,
                "venueChargePaise": pricing["venueOrSectionPaise"],
                "estimatedTotalPaise": pricing["totalEstimatedPaise"],
                "badges": badges,
                "primaryBadge": badges[0]
            })

        # Sorting
        if sort_by == "highest_rated":
            eligible.sort(key=lambda x: (-x["rating"], x["estimatedTotalPaise"]))
        elif sort_by == "nearest":
            eligible.sort(key=lambda x: (x["distanceKm"], x["estimatedTotalPaise"]))
        elif sort_by == "largest_capacity":
            eligible.sort(key=lambda x: (-x["maxGuestCapacity"], x["estimatedTotalPaise"]))
        elif sort_by == "most_services":
            eligible.sort(key=lambda x: (-x["servicesCount"], x["estimatedTotalPaise"]))
        else:
            eligible.sort(key=lambda x: (x["estimatedTotalPaise"], -x["rating"]))

        blocking_summary = []
        alternatives = {}
        if not eligible:
            flat_reasons = []
            for rlist in rejection_reasons.values():
                for r in rlist:
                    if r not in flat_reasons:
                        flat_reasons.append(r)
            blocking_summary = flat_reasons[:4]
            alt_time_dt = start_dt + timedelta(hours=1)
            alt_date_dt = start_dt + timedelta(days=1)
            alternatives = {
                "alternativeTimes": [alt_time_dt.strftime("%H:%M"), (start_dt - timedelta(hours=1)).strftime("%H:%M")],
                "alternativeDates": [alt_date_dt.strftime("%Y-%m-%d")],
                "higherCapacityVenues": alt_higher_cap[:3],
                "customQuoteVenues": alt_custom_quote[:3],
                "nearbyVenues": alt_nearby[:3],
            }

        self.send_json_response({
            "success": True,
            "count": len(eligible),
            "restaurants": eligible,
            "blockingReasons": blocking_summary,
            "rejectionDetails": rejection_reasons,
            "alternatives": alternatives
        })

    def handle_celebration_request(self):
        from datetime import datetime
        body = self.read_json()
        venue_id = str(body.get("venueId") or "").strip()
        occasion = str(body.get("occasion") or "Birthday Celebration").strip()
        booking_type = str(body.get("bookingType") or "special_table").strip()
        event_date = str(body.get("eventDate") or "").strip()
        start_time = str(body.get("startTime") or "19:00").strip()
        duration_hours = max(1, min(12, int(body.get("durationHours") or 3)))
        guest_count = max(1, int(body.get("guestCount") or 2))
        organiser_name = str(body.get("organiserName") or "DineDynamic Guest").strip()
        organiser_phone = str(body.get("organiserPhone") or "").strip()
        section_id = str(body.get("sectionId") or "").strip()
        seating_pref = str(body.get("seatingPref") or "Any Available").strip()
        table_id = str(body.get("tableId") or "").strip()
        decor_ids = body.get("decorationIds") or []
        cake_ids = body.get("cakeIds") or []
        flower_ids = body.get("flowerIds") or []
        service_ids = body.get("serviceIds") or []
        food_pkg_id = str(body.get("foodPackageId") or "").strip()
        deposit_pct = body.get("depositPercent")
        is_draft = bool(body.get("isDraft", False))
        is_surprise = bool(body.get("isSurprise", False))
        surprise_details = body.get("surpriseDetails") or {}
        special_instructions = str(body.get("specialInstructions") or "").strip()[:500]
        music_req = str(body.get("musicRequirements") or "").strip()[:200]
        photo_req = str(body.get("photographyRequirements") or "").strip()[:200]

        if not venue_id or not event_date or not organiser_phone:
            self.send_json_response({"success": False, "error": "MISSING_FIELDS: venueId, eventDate, and organiserPhone are required."}, status=400)
            return

        if booking_type not in ("special_table", "private_section", "entire_venue"):
            self.send_json_response({"success": False, "error": "INVALID_BOOKING_TYPE"}, status=400)
            return

        try:
            start_dt = datetime.strptime(f"{event_date} {start_time}", "%Y-%m-%d %H:%M")
        except ValueError:
            self.send_json_response({"success": False, "error": "INVALID_DATETIME: Use YYYY-MM-DD and HH:MM."}, status=400)
            return

        start_ts = start_dt.timestamp()
        end_ts = start_ts + duration_hours * 3600

        data = load_data()
        now = time.time()
        expire_stale_holds(data.get("reservations", []), now)
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return

        cfg = get_venue_celebration_config(venue)
        if not cfg["enabled"]:
            self.send_json_response({"success": False, "error": "CELEBRATIONS_DISABLED: This restaurant does not accept celebration bookings."}, status=400)
            return
        if occasion not in cfg["supportedOccasions"] and occasion != "Custom Occasion":
            self.send_json_response({"success": False, "error": f"OCCASION_NOT_SUPPORTED: {occasion} is not offered by this venue."}, status=400)
            return
        if booking_type not in cfg["supportedBookingTypes"]:
            self.send_json_response({"success": False, "error": f"BOOKING_TYPE_NOT_SUPPORTED: {booking_type}"}, status=400)
            return

        # Capacity validation
        max_cap = cfg["maxGuestCapacity"]
        if booking_type == "private_section":
            sec = next((s for s in cfg["privateSections"] if s["id"] == section_id), None)
            if not sec:
                self.send_json_response({"success": False, "error": "SECTION_NOT_FOUND"}, status=404)
                return
            if not sec.get("available", True):
                self.send_json_response({"success": False, "error": "SECTION_UNAVAILABLE: Section is disabled."}, status=409)
                return
            max_cap = int(sec.get("maxGuests") or max_cap)
        elif booking_type == "entire_venue":
            if not cfg["entireVenue"].get("enabled", True):
                self.send_json_response({"success": False, "error": "ENTIRE_VENUE_DISABLED"}, status=400)
                return
            max_cap = int(cfg["entireVenue"].get("maxGuests") or max_cap)

        if guest_count > max_cap:
            self.send_json_response({
                "success": False,
                "error": f"CAPACITY_EXCEEDED: {guest_count} guests exceeds max capacity of {max_cap}."
            }, status=400)
            return

        # Conflict checks
        for c in data.get("celebrations", []):
            if c.get("venueId") != venue_id or c.get("status") in ("cancelled", "refunded", "draft"):
                continue
            if c.get("eventStartTs", 0) < end_ts and start_ts < c.get("eventEndTs", 0):
                if c.get("bookingType") == "entire_venue":
                    self.send_json_response({"success": False, "error": "ENTIRE_VENUE_BOOKED: Restaurant has an exclusive event during this window."}, status=409)
                    return
                if booking_type == "entire_venue":
                    self.send_json_response({"success": False, "error": "CONFLICTING_EVENT: Another celebration overlaps this entire-venue window."}, status=409)
                    return
                if booking_type == "private_section" and c.get("bookingType") == "private_section" and c.get("sectionId") == section_id:
                    self.send_json_response({"success": False, "error": "SECTION_UNAVAILABLE: This private section is already reserved for the selected time."}, status=409)
                    return

        affected_reservations = 0
        linked_table_id = table_id
        if booking_type == "special_table":
            overlaps = get_overlapping_reservations(data.get("reservations", []), venue_id, start_ts, duration_hours * 60, now)
            occ_ids = {r.get("tableId") or f"T-{int(r.get('tableNum', 0)):02d}" for r in overlaps}
            tables = get_venue_tables(venue)
            eligible = [t for t in tables if not t.get("isBlocked") and t.get("capacity", 2) >= guest_count and t["tableId"] not in occ_ids]
            if linked_table_id:
                chosen = next((t for t in eligible if t["tableId"] == linked_table_id), None)
                if not chosen:
                    self.send_json_response({"success": False, "error": f"TABLE_UNAVAILABLE: Table {linked_table_id} is unavailable."}, status=409)
                    return
            elif seating_pref and seating_pref != "Any Available":
                norm_p = _SEATING_MAP.get(seating_pref.lower(), seating_pref)
                chosen = next((t for t in eligible if t["seatingCategory"].lower() == norm_p.lower()), None)
                if not chosen:
                    self.send_json_response({"success": False, "error": f"SEATING_UNAVAILABLE: No {norm_p} tables free for {guest_count} guests."}, status=409)
                    return
                linked_table_id = chosen["tableId"]
            elif eligible:
                linked_table_id = eligible[0]["tableId"]
            else:
                self.send_json_response({"success": False, "error": "ALL_TABLES_HELD: No tables free for this celebration window."}, status=409)
                return
        elif booking_type == "entire_venue":
            overlaps = get_overlapping_reservations(data.get("reservations", []), venue_id, start_ts, duration_hours * 60, now)
            affected_reservations = len(overlaps)

        pricing = calculate_celebration_pricing(
            cfg, booking_type, section_id, guest_count,
            decor_ids, cake_ids, flower_ids, service_ids, food_pkg_id, deposit_pct
        )

        if is_draft:
            initial_status = "draft"
        elif booking_type in ("entire_venue", "private_section"):
            initial_status = "awaiting_approval"
        else:
            initial_status = "request_submitted"

        cel_id = f"CEL-{uuid.uuid4().hex[:8].upper()}"
        organiser_token = uuid.uuid4().hex

        cel_record = {
            "id": cel_id,
            "organiserToken": organiser_token,
            "venueId": venue_id,
            "venueName": venue["name"],
            "occasion": occasion,
            "bookingType": booking_type,
            "sectionId": section_id,
            "seatingPref": seating_pref,
            "tableId": linked_table_id,
            "eventDate": event_date,
            "startTime": start_time,
            "durationHours": duration_hours,
            "eventStartTs": start_ts,
            "eventEndTs": end_ts,
            "guestCount": guest_count,
            "organiserName": organiser_name,
            "organiserPhone": organiser_phone,
            "pricing": pricing,
            "totalPaise": pricing["totalEstimatedPaise"],
            "advanceRequiredPaise": pricing["advanceRequiredPaise"],
            "paidPaise": 0,
            "balancePaise": pricing["totalEstimatedPaise"],
            "cancellationPolicy": cfg["cancellationPolicy"],
            "requiresApproval": booking_type in ("entire_venue", "private_section"),
            "affectedReservationsCount": affected_reservations,
            "isSurprise": is_surprise,
            "surpriseDetails": {
                "recipientArrivalTime": str(surprise_details.get("recipientArrivalTime") or ""),
                "decorReadyTime": str(surprise_details.get("decorReadyTime") or ""),
                "staffInstructions": str(surprise_details.get("staffInstructions") or ""),
                "personalMessage": str(surprise_details.get("personalMessage") or ""),
            } if is_surprise else None,
            "specialInstructions": special_instructions,
            "musicRequirements": music_req,
            "photographyRequirements": photo_req,
            "quotation": None,
            "guests": [],
            "status": initial_status,
            "statusHistory": [{"status": initial_status, "at": int(now)}],
            "createdAt": int(now),
        }

        data.setdefault("celebrations", []).append(cel_record)
        save_data(data)
        self.send_json_response({
            "success": True,
            "celebration": cel_record,
            "organiserToken": organiser_token
        })

    def handle_get_celebration_status(self, parsed):
        params = urllib.parse.parse_qs(parsed.query)
        cel_id = params.get("id", [""])[0].strip()
        org_token = params.get("organiserToken", [""])[0].strip() or self.headers.get("X-Organiser-Token", "")
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        viewer_role = "public"
        if org_token and org_token == cel.get("organiserToken"):
            viewer_role = "organiser"
        else:
            session = self.get_authenticated_session()
            if session and session.get("role") in ("owner", "dev"):
                viewer_role = session["role"]
        self.send_json_response({
            "success": True,
            "celebration": sanitize_celebration_for_viewer(cel, viewer_role=viewer_role)
        })

    def handle_get_owner_celebrations(self):
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        target_id = params.get("venueId", [""])[0].strip() if is_dev else venue_id
        if not target_id:
            target_id = venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        cfg = get_venue_celebration_config(venue)
        cels = [c for c in data.get("celebrations", []) if c.get("venueId") == target_id]
        cels.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
        self.send_json_response({
            "success": True,
            "venueId": target_id,
            "config": cfg,
            "celebrations": cels
        })

    def handle_owner_celebrations_config(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        cur = get_venue_celebration_config(venue)
        for key in ("enabled", "supportedOccasions", "supportedBookingTypes", "maxGuestCapacity",
                    "minEventHours", "maxEventHours", "depositOptions", "defaultDepositPercent",
                    "cancellationPolicy", "privateSections", "entireVenue", "decorations",
                    "cakes", "flowers", "services", "foodPackages"):
            if key in body:
                cur[key] = body[key]
        venue["celebrationConfig"] = cur
        save_data(data)
        self.send_json_response({"success": True, "config": cur})

    def handle_owner_celebrations_upload_photo(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        target_id = body.get("venueId") if is_dev and body.get("venueId") else venue_id
        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == target_id), None)
        if not venue:
            self.send_json_response({"success": False, "error": "VENUE_NOT_FOUND"}, status=404)
            return
        file_name = str(body.get("fileName") or "decor.jpg").strip()
        data_url = body.get("dataUrl") or ""
        photo_type = str(body.get("photoType") or "decoration").strip()
        caption = str(body.get("caption") or "").strip()[:140]
        try:
            url_path, byte_len = validate_and_save_seating_photo(target_id, file_name, data_url, sub_folder="celebrations")
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        cfg = get_venue_celebration_config(venue)
        photo_obj = {
            "id": f"cph-{uuid.uuid4().hex[:8]}",
            "url": url_path,
            "photoType": photo_type,
            "caption": caption,
            "sizeBytes": byte_len,
            "createdAt": int(time.time())
        }
        cfg["photos"].append(photo_obj)
        venue["celebrationConfig"] = cfg
        save_data(data)
        self.send_json_response({"success": True, "photo": photo_obj, "photos": cfg["photos"]})

    def handle_owner_celebrations_decision(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        cel_id = str(body.get("celebrationId") or "").strip()
        decision = str(body.get("decision") or "").strip()
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        if not is_dev and cel.get("venueId") != venue_id:
            self.send_json_response({"success": False, "error": "FORBIDDEN"}, status=403)
            return
        decision_map = {
            "approve": "awaiting_advance_payment",
            "reject": "cancelled",
            "start_prep": "preparation_started",
            "setup_ready": "setup_ready",
            "complete": "event_completed",
        }
        next_status = decision_map.get(decision, decision)
        try:
            transition_celebration_status(cel, next_status)
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        save_data(data)
        self.send_json_response({"success": True, "celebration": cel})

    def handle_owner_celebrations_quote(self):
        body = self.read_json()
        auth = self.require_owner()
        if not auth:
            return
        is_dev, venue_id = auth
        cel_id = str(body.get("celebrationId") or "").strip()
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        if not is_dev and cel.get("venueId") != venue_id:
            self.send_json_response({"success": False, "error": "FORBIDDEN"}, status=403)
            return

        venue_paise = max(0, int(body.get("venueChargesPaise") or 0))
        food_paise = max(0, int(body.get("foodPackagePaise") or 0))
        decor_paise = max(0, int(body.get("decorationChargesPaise") or 0))
        cake_paise = max(0, int(body.get("cakeChargesPaise") or 0))
        services_paise = max(0, int(body.get("additionalServicesPaise") or 0))
        total_paise = venue_paise + food_paise + decor_paise + cake_paise + services_paise
        adv_paise = max(0, int(body.get("advanceRequiredPaise") or math.ceil(total_paise * 0.3)))
        valid_hours = max(1, int(body.get("validHours") or 48))

        now = int(time.time())
        cel["quotation"] = {
            "id": f"Q-{uuid.uuid4().hex[:6].upper()}",
            "venueChargesPaise": venue_paise,
            "foodPackagePaise": food_paise,
            "decorationChargesPaise": decor_paise,
            "cakeChargesPaise": cake_paise,
            "additionalServicesPaise": services_paise,
            "totalPaise": total_paise,
            "advanceRequiredPaise": adv_paise,
            "notes": str(body.get("notes") or "").strip()[:300],
            "createdAt": now,
            "expiresAt": now + valid_hours * 3600,
            "status": "pending"
        }
        try:
            transition_celebration_status(cel, "quotation_sent")
            transition_celebration_status(cel, "awaiting_customer_confirmation")
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        save_data(data)
        self.send_json_response({"success": True, "celebration": cel})

    def handle_celebration_quote_response(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        action = str(body.get("action") or "").strip()
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel or not cel.get("quotation"):
            self.send_json_response({"success": False, "error": "QUOTATION_NOT_FOUND"}, status=404)
            return
        q = cel["quotation"]
        if time.time() > q.get("expiresAt", 0):
            self.send_json_response({"success": False, "error": "QUOTATION_EXPIRED"}, status=410)
            return
        try:
            if action == "accept":
                q["status"] = "accepted"
                cel["totalPaise"] = q["totalPaise"]
                cel["advanceRequiredPaise"] = q["advanceRequiredPaise"]
                cel["balancePaise"] = max(0, q["totalPaise"] - cel.get("paidPaise", 0))
                transition_celebration_status(cel, "awaiting_advance_payment")
            elif action == "reject":
                q["status"] = "rejected"
                transition_celebration_status(cel, "cancelled")
            else:
                self.send_json_response({"success": False, "error": "INVALID_ACTION"}, status=400)
                return
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        save_data(data)
        self.send_json_response({"success": True, "celebration": cel})

    def handle_celebration_pay_advance(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        pay_mode = str(body.get("paymentMode") or "advance").strip()  # advance | full | balance
        gateway_verified = bool(body.get("gatewayVerified", False))
        gateway_ref = str(body.get("gatewayPaymentId") or "").strip()

        if not gateway_verified or not gateway_ref:
            self.send_json_response({
                "success": False,
                "error": "PAYMENT_FAILED: Payment was not verified by gateway."
            }, status=400)
            return

        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return

        if cel.get("status") not in ("request_submitted", "awaiting_approval", "awaiting_advance_payment", "confirmed"):
            self.send_json_response({"success": False, "error": f"INVALID_PAYMENT_STATE: Status is {cel.get('status')}"}, status=400)
            return

        total_paise = int(cel.get("totalPaise") or 0)
        paid_so_far = int(cel.get("paidPaise") or 0)
        if pay_mode == "full":
            amount_paise = max(0, total_paise - paid_so_far)
        elif pay_mode == "balance":
            amount_paise = max(0, total_paise - paid_so_far)
        else:
            amount_paise = min(total_paise - paid_so_far, int(cel.get("advanceRequiredPaise") or math.ceil(total_paise * 0.2)))

        if amount_paise <= 0:
            self.send_json_response({"success": False, "error": "NOTHING_TO_PAY"}, status=400)
            return

        now = time.time()
        txn_id = f"TXN-CEL-{int(now * 1000) % 1000000:06d}"
        payment_rec = {
            "id": txn_id,
            "celebrationId": cel_id,
            "venueId": cel["venueId"],
            "venueName": cel["venueName"],
            "guestName": cel["organiserName"],
            "payablePaise": amount_paise,
            "gatewayPaymentId": gateway_ref,
            "paymentMode": pay_mode,
            "status": "PAID",
            "createdAt": now
        }
        data.setdefault("payments", []).append(payment_rec)
        cel["paidPaise"] = paid_so_far + amount_paise
        cel["balancePaise"] = max(0, total_paise - cel["paidPaise"])
        cel.setdefault("paymentRecords", []).append(payment_rec)

        if cel.get("status") != "confirmed":
            try:
                transition_celebration_status(cel, "confirmed")
            except ValueError:
                cel["status"] = "confirmed"
                cel.setdefault("statusHistory", []).append({"status": "confirmed", "at": int(now)})

        save_data(data)
        self.send_json_response({"success": True, "payment": payment_rec, "celebration": cel})

    def handle_celebration_cancel(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        reason = str(body.get("reason") or "Cancelled by organiser").strip()[:200]
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        try:
            if cel.get("paidPaise", 0) > 0:
                transition_celebration_status(cel, "refund_pending")
            else:
                transition_celebration_status(cel, "cancelled")
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        cel["cancellationReason"] = reason
        save_data(data)
        self.send_json_response({"success": True, "celebration": cel})

    def handle_celebration_refund(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        auth = self.require_owner()
        if not auth:
            return
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        try:
            transition_celebration_status(cel, "refunded")
        except ValueError as ve:
            self.send_json_response({"success": False, "error": str(ve)}, status=400)
            return
        cel["refundedPaise"] = int(body.get("refundPaise") or cel.get("paidPaise") or 0)
        save_data(data)
        self.send_json_response({"success": True, "celebration": cel})

    def handle_celebration_invite(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        org_token = str(body.get("organiserToken") or "").strip()
        guests = body.get("guests") or []
        split_food = bool(body.get("splitFoodExpenses", False))
        split_deposit_confirmed = bool(body.get("splitDepositConfirmed", False))

        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        if org_token and org_token != cel.get("organiserToken"):
            self.send_json_response({"success": False, "error": "FORBIDDEN: Invalid organiser token."}, status=403)
            return

        existing = cel.setdefault("guests", [])
        for g in guests:
            name = str(g.get("name") or "").strip()
            phone = str(g.get("phone") or "").strip()
            if not name:
                continue
            existing.append({
                "id": f"gst-{uuid.uuid4().hex[:6]}",
                "name": name,
                "phone": phone,
                "rsvp": "invited"
            })

        total_attendees = max(1, len(existing) + 1)
        food_paise = int((cel.get("pricing") or {}).get("foodPaise") or 0)
        deposit_paise = int(cel.get("advanceRequiredPaise") or 0)
        per_guest_food = math.ceil(food_paise / total_attendees) if split_food and food_paise > 0 else 0
        per_guest_deposit = math.ceil(deposit_paise / total_attendees) if (split_deposit_confirmed and deposit_paise > 0) else 0

        cel["expenseSplit"] = {
            "splitFoodExpenses": split_food,
            "splitDepositConfirmed": split_deposit_confirmed,
            "perGuestFoodPaise": per_guest_food,
            "perGuestDepositPaise": per_guest_deposit
        }
        save_data(data)
        self.send_json_response({
            "success": True,
            "guests": existing,
            "expenseSplit": cel["expenseSplit"],
            "publicInvite": sanitize_celebration_for_viewer(cel, viewer_role="public")
        })

    def handle_celebration_rsvp(self):
        body = self.read_json()
        cel_id = str(body.get("celebrationId") or "").strip()
        guest_id = str(body.get("guestId") or "").strip()
        rsvp = str(body.get("rsvp") or "attending").strip()
        if rsvp not in ("attending", "declined", "maybe"):
            self.send_json_response({"success": False, "error": "INVALID_RSVP"}, status=400)
            return
        data = load_data()
        cel = next((c for c in data.get("celebrations", []) if c.get("id") == cel_id), None)
        if not cel:
            self.send_json_response({"success": False, "error": "CELEBRATION_NOT_FOUND"}, status=404)
            return
        gst = next((g for g in cel.get("guests", []) if g.get("id") == guest_id), None)
        if not gst:
            self.send_json_response({"success": False, "error": "GUEST_NOT_FOUND"}, status=404)
            return
        gst["rsvp"] = rsvp
        save_data(data)
        self.send_json_response({"success": True, "guest": gst})

    # -------------------------------------------------------------------------
    # PHASE 5, 6, 7: STAFF ROLES, SECTIONS, ALERTS/ESCALATION & GUEST QR FLOW
    # -------------------------------------------------------------------------
    def handle_staff_login(self):
        body = self.read_json()
        username = (body.get("username") or "").strip().lower()
        password = body.get("password") or ""
        venue_id = (body.get("venueId") or "").strip()
        if not username or not password:
            self.send_json_response({"success": False, "error": "Username and password are required."}, status=400)
            return
        data = load_data()
        staff = next(
            (
                s for s in data.get("staffMembers", [])
                if s.get("isActive", True)
                and s.get("username", "").lower() == username
                and (not venue_id or s.get("venueId") == venue_id)
            ),
            None,
        )
        if not staff or not verify_password(staff.get("passwordHash", ""), password):
            self.send_json_response({"success": False, "error": "Invalid staff username or password."}, status=401)
            return
        token = generate_session_token(staff["id"], staff["role"])
        data.setdefault("sessions", {})[token] = {
            "userId": staff["id"],
            "staffId": staff["id"],
            "staffName": staff["name"],
            "role": staff["role"],
            "linkedVenueId": staff["venueId"],
            "createdAt": time.time(),
        }
        save_data(data)
        safe_staff = {k: v for k, v in staff.items() if k != "passwordHash"}
        self.send_json_response(
            {"success": True, "token": token, "staff": safe_staff},
            set_cookie=build_session_cookie(token),
        )

    def handle_owner_get_staff(self):
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager"))
        if not auth:
            return
        data = load_data()
        vid = auth["venueId"]
        venue = next((v for v in data.get("venues", []) if v.get("id") == vid), None)
        if not venue and auth["isDev"]:
            venue = data.get("venues", [None])[0]
            vid = venue["id"] if venue else vid
        staff_list = [
            {k: v for k, v in s.items() if k != "passwordHash"}
            for s in data.get("staffMembers", [])
            if s.get("venueId") == vid and s.get("isActive", True)
        ]
        settings = get_venue_staff_settings(data, vid)
        sections = data.get("shiftSections", {}).get(vid, {})
        tables = get_venue_tables(venue) if venue else []
        self.send_json_response({
            "success": True,
            "venueId": vid,
            "staff": staff_list,
            "settings": settings,
            "sections": sections,
            "tables": tables,
        })

    def handle_owner_add_staff(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner",), requested_venue_id=body.get("venueId"))
        if not auth:
            return
        name = (body.get("name") or "").strip()
        role = (body.get("role") or "").strip().lower()
        username = (body.get("username") or "").strip().lower()
        password = body.get("password") or ""
        if role not in ("owner", "manager", "waiter", "kitchen"):
            self.send_json_response({"success": False, "error": "Role must be owner, manager, waiter, or kitchen."}, status=400)
            return
        if not name or not username or len(password) < 4:
            self.send_json_response({"success": False, "error": "Name, username, and password (min 4 chars) are required."}, status=400)
            return
        data = load_data()
        vid = auth["venueId"]
        if any(s.get("username", "").lower() == username and s.get("isActive", True) for s in data.get("staffMembers", [])):
            self.send_json_response({"success": False, "error": "That staff login username is already in use."}, status=409)
            return
        staff_id = f"STF-{secrets.token_hex(4).upper()}"
        member = {
            "id": staff_id,
            "venueId": vid,
            "name": name,
            "role": role,
            "username": username,
            "passwordHash": hash_password(password),
            "status": "available",
            "manualStatus": "available",
            "autoBusy": False,
            "assignedTables": [],
            "isActive": True,
            "createdAt": time.time(),
        }
        data.setdefault("staffMembers", []).append(member)
        save_data(data)
        safe = {k: v for k, v in member.items() if k != "passwordHash"}
        self.send_json_response({"success": True, "staff": safe})

    def handle_owner_remove_staff(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner",))
        if not auth:
            return
        staff_id = (body.get("staffId") or "").strip()
        data = load_data()
        member = next((s for s in data.get("staffMembers", []) if s.get("id") == staff_id), None)
        if not member:
            self.send_json_response({"success": False, "error": "Staff member not found."}, status=404)
            return
        if not auth["isDev"] and member.get("venueId") != auth["venueId"]:
            self.send_json_response({"success": False, "error": "FORBIDDEN: Cannot modify another cafe's staff."}, status=403)
            return
        member["isActive"] = False
        sections = data.setdefault("shiftSections", {}).setdefault(member["venueId"], {})
        for tbl_id, wid in list(sections.items()):
            if wid == staff_id:
                del sections[tbl_id]
        save_data(data)
        self.send_json_response({"success": True})

    def handle_owner_staff_settings(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager"), requested_venue_id=body.get("venueId"))
        if not auth:
            return
        data = load_data()
        vid = auth["venueId"]
        settings = get_venue_staff_settings(data, vid)
        if "busyThreshold" in body:
            settings["busyThreshold"] = max(1, min(20, int(body["busyThreshold"])))
        if "escalateWaiterSec" in body:
            settings["escalateWaiterSec"] = max(1, min(600, int(body["escalateWaiterSec"])))
        if "escalateManagerSec" in body:
            settings["escalateManagerSec"] = max(2, min(1800, int(body["escalateManagerSec"])))
        if "foodLateMultiplier" in body:
            settings["foodLateMultiplier"] = max(1.0, min(5.0, float(body["foodLateMultiplier"])))
        data.setdefault("venueStaffSettings", {})[vid] = settings
        recompute_waiter_busy_statuses(data, vid)
        save_data(data)
        self.send_json_response({"success": True, "settings": settings})

    def handle_staff_assign_sections(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager"), requested_venue_id=body.get("venueId"))
        if not auth:
            return
        waiter_id = (body.get("waiterId") or "").strip()
        table_ids = [str(t).strip() for t in (body.get("tableIds") or []) if str(t).strip()]
        data = load_data()
        vid = auth["venueId"]
        waiter = next((s for s in data.get("staffMembers", []) if s.get("id") == waiter_id and s.get("isActive", True)), None)
        if not waiter or waiter.get("venueId") != vid:
            self.send_json_response({"success": False, "error": "Waiter not found in this cafe."}, status=404)
            return
        sections = data.setdefault("shiftSections", {}).setdefault(vid, {})
        for tbl_id, wid in list(sections.items()):
            if wid == waiter_id and tbl_id not in table_ids:
                del sections[tbl_id]
        for tbl_id in table_ids:
            sections[tbl_id] = waiter_id
        for s in data.get("staffMembers", []):
            if s.get("venueId") == vid and s.get("isActive", True):
                s["assignedTables"] = [t for t, wid in sections.items() if wid == s["id"]]
        save_data(data)
        self.send_json_response({"success": True, "sections": sections})

    def handle_staff_set_status(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager", "waiter"))
        if not auth:
            return
        new_status = (body.get("status") or "").strip().lower()
        if new_status not in ("available", "busy"):
            self.send_json_response({"success": False, "error": "Status must be 'available' or 'busy'."}, status=400)
            return
        target_id = (body.get("staffId") or auth["staffId"] or "").strip()
        data = load_data()
        member = next((s for s in data.get("staffMembers", []) if s.get("id") == target_id and s.get("isActive", True)), None)
        if not member:
            self.send_json_response({"success": False, "error": "Staff profile not found."}, status=404)
            return
        if not auth["isDev"] and member.get("venueId") != auth["venueId"]:
            self.send_json_response({"success": False, "error": "FORBIDDEN: Cannot update another cafe's staff."}, status=403)
            return
        if auth["role"] == "waiter" and target_id != auth["staffId"]:
            self.send_json_response({"success": False, "error": "FORBIDDEN: Waiters can only change their own status."}, status=403)
            return
        member["manualStatus"] = new_status
        recompute_waiter_busy_statuses(data, member["venueId"])
        save_data(data)
        self.send_json_response({"success": True, "status": member["status"], "autoBusy": member.get("autoBusy", False)})

    def handle_staff_dashboard(self, parsed):
        qs = urllib.parse.parse_qs(parsed.query)
        req_vid = qs.get("venueId", [None])[0]
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager", "waiter", "kitchen"), requested_venue_id=req_vid)
        if not auth:
            return
        data = load_data()
        vid = auth["venueId"]
        venue = next((v for v in data.get("venues", []) if v.get("id") == vid), None)
        if not venue and auth["isDev"]:
            venue = data.get("venues", [None])[0]
            vid = venue["id"] if venue else vid
        changed = evaluate_venue_escalations(data, vid)
        if changed:
            save_data(data)

        sections = data.get("shiftSections", {}).get(vid, {})
        staff_list = [
            {k: v for k, v in s.items() if k != "passwordHash"}
            for s in data.get("staffMembers", [])
            if s.get("venueId") == vid and s.get("isActive", True)
        ]
        me = next((s for s in staff_list if s["id"] == auth["staffId"]), None)
        my_table_ids = set(me.get("assignedTables", [])) if me else set()

        raw_tables = get_venue_tables(venue) if venue else []
        now_ts = time.time()
        live_tables = []
        for t in raw_tables:
            tid = t["tableId"]
            active_res = next(
                (r for r in data.get("reservations", [])
                 if r.get("venueId") == vid and r.get("tableId") == tid
                 and r.get("status") in ("held", "confirmed", "paid_confirmed", "seated")
                 and r.get("expiresAt", now_ts + 9999) > now_ts),
                None,
            )
            active_walkin = next(
                (w for w in data.get("walkInSessions", [])
                 if w.get("venueId") == vid and w.get("tableId") == tid and w.get("status") == "active"),
                None,
            )
            is_mine = tid in my_table_ids
            live_tables.append({
                "tableId": tid,
                "capacity": t.get("capacity", 4),
                "seatingCategory": t.get("seatingCategory", "Centre"),
                "assignedWaiterId": sections.get(tid),
                "isMine": is_mine,
                "state": "booked" if active_res else ("walk_in" if active_walkin else "free"),
            })
        live_tables.sort(key=lambda x: (0 if x["isMine"] else 1, x["tableId"]))

        all_alerts = [a for a in data.get("staffAlerts", []) if a.get("venueId") == vid]
        open_alerts = [a for a in all_alerts if a.get("status") == "open"]
        acked_alerts = [a for a in all_alerts if a.get("status") == "acknowledged"]
        avg_resp = round(sum(a.get("responseTimeSec", 0) for a in acked_alerts) / len(acked_alerts), 1) if acked_alerts else 0.0

        orders = []
        for w in data.get("walkInSessions", []):
            if w.get("venueId") == vid and w.get("status") == "active":
                for o in w.get("orders", []):
                    orders.append({**o, "tableId": w["tableId"], "sessionId": w["id"]})

        late_orders = [o for o in orders if o.get("lateAlertSent")]
        self.send_json_response({
            "success": True,
            "venueId": vid,
            "venueName": venue["name"] if venue else "",
            "me": me or {"id": auth["staffId"], "name": auth["staffName"], "role": auth["role"], "status": "available"},
            "staff": staff_list,
            "tables": live_tables,
            "alerts": sorted(all_alerts, key=lambda a: (0 if a["status"] == "open" else 1, -a["createdAt"]))[:60],
            "orders": sorted(orders, key=lambda o: -o.get("createdAt", 0))[:40],
            "settings": get_venue_staff_settings(data, vid),
            "managerMetrics": {
                "liveTablesOccupied": len([t for t in live_tables if t["state"] != "free"]),
                "totalTables": len(live_tables),
                "openAlerts": len(open_alerts),
                "avgResponseSec": avg_resp,
                "lateOrders": len(late_orders),
            },
        })

    def handle_staff_ack_alert(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager", "waiter", "kitchen"))
        if not auth:
            return
        alert_id = (body.get("alertId") or "").strip()
        data = load_data()
        alert = next((a for a in data.get("staffAlerts", []) if a.get("id") == alert_id), None)
        if not alert:
            self.send_json_response({"success": False, "error": "Alert not found."}, status=404)
            return
        if not auth["isDev"] and alert.get("venueId") != auth["venueId"]:
            self.send_json_response({"success": False, "error": "FORBIDDEN: Cannot acknowledge another cafe's alert."}, status=403)
            return
        now_ts = time.time()
        if alert.get("status") != "acknowledged":
            alert["status"] = "acknowledged"
            alert["acknowledgedAt"] = now_ts
            alert["acknowledgedByStaffId"] = auth["staffId"]
            alert["acknowledgedByName"] = auth["staffName"]
            alert["responseTimeSec"] = round(max(0.1, now_ts - alert.get("createdAt", now_ts)), 1)
            recompute_waiter_busy_statuses(data, alert["venueId"])
            save_data(data)
        self.send_json_response({"success": True, "alert": alert})

    def handle_staff_order_status(self):
        body = self.read_json()
        auth = self.require_cafe_staff(allowed_roles=("owner", "manager", "waiter", "kitchen"))
        if not auth:
            return
        order_id = (body.get("orderId") or "").strip()
        new_status = (body.get("status") or "").strip().lower()
        if new_status not in ("preparing", "ready", "served"):
            self.send_json_response({"success": False, "error": "Invalid order status."}, status=400)
            return
        data = load_data()
        for w in data.get("walkInSessions", []):
            if not auth["isDev"] and w.get("venueId") != auth["venueId"]:
                continue
            for o in w.get("orders", []):
                if o.get("id") == order_id:
                    o["status"] = new_status
                    save_data(data)
                    self.send_json_response({"success": True, "order": o})
                    return
        self.send_json_response({"success": False, "error": "Order not found."}, status=404)

    def require_diner_session(self):
        """Enforce authenticated user account for table QR scan & dine-in ordering."""
        session = self.get_authenticated_session()
        if not session or not session.get("userId"):
            self.send_json_response(
                {"success": False, "requiresAuth": True, "error": "LOGIN_REQUIRED: Please sign in to scan and order at a table."},
                status=401,
            )
            return None
        return session

    def handle_guest_table_scan(self, parsed):
        qs = urllib.parse.parse_qs(parsed.query)
        venue_id = (qs.get("venueId", [""])[0] or "").strip()
        table_id = (qs.get("tableId", [""])[0] or "").strip()
        hold_id = (qs.get("holdId", [""])[0] or "").strip()

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue or not table_id:
            self.send_json_response({"success": False, "error": "Cafe or table not found."}, status=404)
            return

        session = self.require_diner_session()
        if not session:
            return
        user_id = session["userId"]
        now_ts = time.time()

        booking = find_table_booking_conflict(data, venue_id, table_id, now_ts)
        menu = enrich_menu_placeholders(venue.get("menu", []))

        if booking:
            is_owner_of_booking = (
                (booking.get("userId") and booking.get("userId") == user_id)
                or (hold_id and booking.get("holdId") == hold_id)
            )
            if is_owner_of_booking:
                reqs = build_guest_safe_requests(data, venue_id, table_id)
                self.send_json_response({
                    "success": True,
                    "mode": "booked",
                    "tableLabel": f"Your table {table_id}",
                    "venueName": venue["name"],
                    "tableId": table_id,
                    "reservation": {
                        "id": booking.get("id"),
                        "holdId": booking.get("holdId"),
                        "preOrder": booking.get("preOrder", []),
                        "status": booking.get("status"),
                    },
                    "menu": menu,
                    "requests": reqs,
                })
                return
            client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
            if check_rate_limit(client_ip, bucket=f"reserved_scan:{venue_id}:{table_id}", limit=2, window_sec=30):
                create_staff_alert(data, venue_id, table_id, "reserved_table_scan", f"Diner scanned reserved table {table_id}")
                save_data(data)
            self.send_json_response({
                "success": True,
                "mode": "reserved",
                "message": "This table is reserved",
                "venueName": venue["name"],
                "tableId": table_id,
            })
            return

        walkin = next(
            (w for w in data.get("walkInSessions", [])
             if w.get("venueId") == venue_id and w.get("tableId") == table_id and w.get("status") == "active"),
            None,
        )
        if walkin and walkin.get("userId") and walkin.get("userId") != user_id:
            client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
            if check_rate_limit(client_ip, bucket=f"reserved_scan:{venue_id}:{table_id}", limit=2, window_sec=30):
                create_staff_alert(data, venue_id, table_id, "reserved_table_scan", f"Diner scanned occupied table {table_id}")
                save_data(data)
            self.send_json_response({
                "success": True,
                "mode": "reserved",
                "message": "This table is reserved",
                "venueName": venue["name"],
                "tableId": table_id,
            })
            return

        if not walkin:
            walkin = {
                "id": f"WLK-{secrets.token_hex(4).upper()}",
                "venueId": venue_id,
                "tableId": table_id,
                "userId": user_id,
                "userName": session.get("userName") or "Diner",
                "status": "active",
                "createdAt": now_ts,
                "orders": [],
            }
            data.setdefault("walkInSessions", []).append(walkin)
            save_data(data)
        reqs = build_guest_safe_requests(data, venue_id, table_id)
        self.send_json_response({
            "success": True,
            "mode": "walk_in",
            "tableLabel": f"Table {table_id}",
            "venueName": venue["name"],
            "tableId": table_id,
            "orders": walkin.get("orders", []),
            "menu": menu,
            "requests": reqs,
        })

    def handle_guest_request(self):
        session = self.require_diner_session()
        if not session:
            return
        user_id = session["userId"]
        body = self.read_json()
        venue_id = (body.get("venueId") or "").strip()
        table_id = (body.get("tableId") or "").strip()
        req_type = (body.get("requestType") or "call_waiter").strip().lower()
        note = (body.get("note") or "").strip()[:160]
        hold_id = (body.get("holdId") or "").strip()
        if req_type not in ("call_waiter", "bill_request", "payment_problem"):
            self.send_json_response({"success": False, "error": "Invalid request type."}, status=400)
            return

        client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        if not check_rate_limit(client_ip, bucket=f"guest_req:{venue_id}:{table_id}", limit=3, window_sec=60):
            self.send_json_response({"success": False, "error": "RATE_LIMITED: Please wait before sending another request."}, status=429)
            return

        data = load_data()
        now_ts = time.time()
        booking = find_table_booking_conflict(data, venue_id, table_id, now_ts)
        if booking:
            is_owner = (
                (booking.get("userId") == user_id)
                or (hold_id and booking.get("holdId") == hold_id)
            )
            if not is_owner:
                create_staff_alert(data, venue_id, table_id, "reserved_table_scan", f"Diner at reserved table {table_id} requested help")
                save_data(data)
                self.send_json_response({"success": False, "reserved": True, "error": "This table is reserved"}, status=409)
                return

        walkin = next(
            (w for w in data.get("walkInSessions", [])
             if w.get("venueId") == venue_id and w.get("tableId") == table_id and w.get("status") == "active"),
            None,
        )
        if walkin and walkin.get("userId") and walkin.get("userId") != user_id:
            self.send_json_response({"success": False, "reserved": True, "error": "This table is reserved"}, status=409)
            return

        label_map = {"call_waiter": "Call waiter", "bill_request": "Bill request", "payment_problem": "Payment problem"}
        msg = f"{label_map[req_type]}" + (f": {note}" if note else "")
        alert = create_staff_alert(data, venue_id, table_id, req_type, msg)
        save_data(data)
        self.send_json_response({
            "success": True,
            "request": {
                "id": alert["id"],
                "type": req_type,
                "status": "Waiter notified",
                "createdAt": alert["createdAt"],
            },
        })

    def handle_guest_order(self):
        session = self.require_diner_session()
        if not session:
            return
        user_id = session["userId"]
        body = self.read_json()
        venue_id = (body.get("venueId") or "").strip()
        table_id = (body.get("tableId") or "").strip()
        items_in = body.get("items") or []
        hold_id = (body.get("holdId") or "").strip()

        client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        if not check_rate_limit(client_ip, bucket=f"guest_order:{venue_id}:{table_id}", limit=3, window_sec=60):
            self.send_json_response({"success": False, "error": "RATE_LIMITED: Too many orders. Please wait a moment."}, status=429)
            return

        data = load_data()
        venue = next((v for v in data.get("venues", []) if v.get("id") == venue_id), None)
        if not venue or not items_in:
            self.send_json_response({"success": False, "error": "Cafe or order items missing."}, status=400)
            return

        now_ts = time.time()
        booking = find_table_booking_conflict(data, venue_id, table_id, now_ts)
        if booking:
            is_owner = (
                (booking.get("userId") == user_id)
                or (hold_id and booking.get("holdId") == hold_id)
            )
            if not is_owner:
                create_staff_alert(data, venue_id, table_id, "reserved_table_scan", f"Diner tried ordering at reserved table {table_id}")
                save_data(data)
                self.send_json_response({"success": False, "reserved": True, "error": "This table is reserved"}, status=409)
                return

        walkin = next(
            (w for w in data.get("walkInSessions", [])
             if w.get("venueId") == venue_id and w.get("tableId") == table_id and w.get("status") == "active"),
            None,
        )
        if walkin and walkin.get("userId") and walkin.get("userId") != user_id:
            self.send_json_response({"success": False, "reserved": True, "error": "This table is reserved"}, status=409)
            return

        menu_by_name = {m["name"]: m for m in venue.get("menu", [])}
        priced_items = []
        total_paise = 0
        max_prep = int(venue.get("prepMinutes", 15) or 15)
        for it in items_in:
            name = (it.get("name") or "").strip()
            qty = max(1, min(20, int(it.get("qty") or 1)))
            m = menu_by_name.get(name)
            if not m:
                continue
            p = int(m.get("pricePaise", 0))
            total_paise += p * qty
            priced_items.append({"name": m["name"], "qty": qty, "pricePaise": p})
        if not priced_items:
            self.send_json_response({"success": False, "error": "No valid menu items selected."}, status=400)
            return

        if not walkin:
            walkin = {
                "id": f"WLK-{secrets.token_hex(4).upper()}",
                "venueId": venue_id,
                "tableId": table_id,
                "userId": user_id,
                "userName": session.get("userName") or "Diner",
                "status": "active",
                "createdAt": now_ts,
                "orders": [],
            }
            data.setdefault("walkInSessions", []).append(walkin)

        order = {
            "id": f"ORD-{secrets.token_hex(4).upper()}",
            "items": priced_items,
            "totalPaise": total_paise,
            "prepMinutes": max_prep,
            "status": "preparing",
            "createdAt": now_ts,
            "lateAlertSent": False,
        }
        walkin.setdefault("orders", []).append(order)
        summary = ", ".join(f"{x['qty']}x {x['name']}" for x in priced_items[:3])
        create_staff_alert(data, venue_id, table_id, "new_order", f"New table order: {summary}")
        save_data(data)
        self.send_json_response({
            "success": True,
            "order": order,
            "status": "Waiter notified",
        })

    def handle_guest_status(self, parsed):
        session = self.require_diner_session()
        if not session:
            return
        qs = urllib.parse.parse_qs(parsed.query)
        venue_id = (qs.get("venueId", [""])[0] or "").strip()
        table_id = (qs.get("tableId", [""])[0] or "").strip()
        data = load_data()
        reqs = build_guest_safe_requests(data, venue_id, table_id)
        self.send_json_response({"success": True, "requests": reqs})


def get_venue_staff_settings(data, venue_id):
    defaults = {
        "busyThreshold": 4,
        "escalateWaiterSec": 60,
        "escalateManagerSec": 180,
        "foodLateMultiplier": 1.5,
    }
    saved = data.get("venueStaffSettings", {}).get(venue_id, {})
    return {**defaults, **saved}


def recompute_waiter_busy_statuses(data, venue_id):
    settings = get_venue_staff_settings(data, venue_id)
    threshold = int(settings.get("busyThreshold", 4))
    open_counts = {}
    for a in data.get("staffAlerts", []):
        if a.get("venueId") == venue_id and a.get("status") == "open" and a.get("assignedStaffId"):
            wid = a["assignedStaffId"]
            open_counts[wid] = open_counts.get(wid, 0) + 1

    for s in data.get("staffMembers", []):
        if s.get("venueId") == venue_id and s.get("isActive", True) and s.get("role") == "waiter":
            cnt = open_counts.get(s["id"], 0)
            if cnt >= threshold:
                s["status"] = "busy"
                s["autoBusy"] = True
            else:
                s["status"] = s.get("manualStatus", "available")
                s["autoBusy"] = False


def create_staff_alert(data, venue_id, table_id, request_type, message, target_role=None):
    now_ts = time.time()
    sections = data.get("shiftSections", {}).get(venue_id, {})
    waiters = [
        s for s in data.get("staffMembers", [])
        if s.get("venueId") == venue_id and s.get("isActive", True) and s.get("role") == "waiter"
    ]
    assigned_id = None
    assigned_role = target_role or "waiter"
    escalation_level = 0
    tried = []

    if assigned_role == "kitchen":
        kitchen_staff = next(
            (s for s in data.get("staffMembers", [])
             if s.get("venueId") == venue_id and s.get("isActive", True) and s.get("role") == "kitchen"),
            None,
        )
        if kitchen_staff:
            assigned_id = kitchen_staff["id"]
            tried.append(assigned_id)
    else:
        primary_id = sections.get(table_id)
        primary = next((w for w in waiters if w["id"] == primary_id), None)
        if primary and primary.get("status") == "available":
            assigned_id = primary["id"]
            tried.append(assigned_id)
        else:
            if primary:
                tried.append(primary["id"])
                escalation_level = 1
            avail = next((w for w in waiters if w.get("status") == "available" and w["id"] not in tried), None)
            if avail:
                assigned_id = avail["id"]
                tried.append(assigned_id)
            elif primary:
                assigned_id = primary["id"]
            elif waiters:
                assigned_id = waiters[0]["id"]
                tried.append(assigned_id)

    alert = {
        "id": f"ALT-{secrets.token_hex(4).upper()}",
        "venueId": venue_id,
        "tableId": table_id,
        "requestType": request_type,
        "message": message,
        "assignedStaffId": assigned_id,
        "assignedRole": assigned_role,
        "triedStaffIds": tried,
        "status": "open",
        "escalationLevel": escalation_level,
        "createdAt": now_ts,
        "lastEscalatedAt": now_ts if escalation_level > 0 else None,
        "acknowledgedAt": None,
        "acknowledgedByStaffId": None,
        "acknowledgedByName": None,
        "responseTimeSec": None,
    }
    data.setdefault("staffAlerts", []).append(alert)
    recompute_waiter_busy_statuses(data, venue_id)
    return alert


def evaluate_venue_escalations(data, venue_id, now_ts=None):
    now_ts = now_ts or time.time()
    settings = get_venue_staff_settings(data, venue_id)
    waiter_sec = float(settings.get("escalateWaiterSec", 60))
    mgr_sec = float(settings.get("escalateManagerSec", 180))
    late_mult = float(settings.get("foodLateMultiplier", 1.5))
    changed = False

    staff_by_id = {
        s["id"]: s for s in data.get("staffMembers", [])
        if s.get("venueId") == venue_id and s.get("isActive", True)
    }
    waiters = [s for s in staff_by_id.values() if s.get("role") == "waiter"]
    manager = next((s for s in staff_by_id.values() if s.get("role") == "manager"), None)

    for a in data.get("staffAlerts", []):
        if a.get("venueId") != venue_id or a.get("status") != "open":
            continue
        age = now_ts - float(a.get("createdAt", now_ts))
        cur_staff = staff_by_id.get(a.get("assignedStaffId"))
        cur_busy = bool(cur_staff and cur_staff.get("manualStatus") == "busy")

        if a.get("escalationLevel", 0) == 0 and (age >= waiter_sec or cur_busy):
            tried = set(a.get("triedStaffIds") or [])
            next_w = next((w for w in waiters if w.get("status") == "available" and w["id"] not in tried), None)
            if next_w:
                a["assignedStaffId"] = next_w["id"]
                a.setdefault("triedStaffIds", []).append(next_w["id"])
                a["escalationLevel"] = 1
                a["lastEscalatedAt"] = now_ts
                changed = True

        if a.get("escalationLevel", 0) < 2 and age >= mgr_sec:
            a["escalationLevel"] = 2
            a["assignedRole"] = "manager"
            if manager:
                a["assignedStaffId"] = manager["id"]
            a["lastEscalatedAt"] = now_ts
            changed = True

    for w in data.get("walkInSessions", []):
        if w.get("venueId") != venue_id or w.get("status") != "active":
            continue
        for o in w.get("orders", []):
            if o.get("status") == "preparing" and not o.get("lateAlertSent"):
                prep_sec = max(1.0, float(o.get("prepMinutes", 15)) * 60.0)
                if (now_ts - float(o.get("createdAt", now_ts))) > (prep_sec * late_mult):
                    o["lateAlertSent"] = True
                    create_staff_alert(data, venue_id, w["tableId"], "food_late", f"Food late for {w['tableId']} (Order {o['id']})", target_role="kitchen")
                    create_staff_alert(data, venue_id, w["tableId"], "food_late", f"Food late for {w['tableId']} (Order {o['id']})", target_role="waiter")
                    changed = True

    recompute_waiter_busy_statuses(data, venue_id)
    return changed


def find_table_booking_conflict(data, venue_id, table_id, now_ts=None):
    now_ts = now_ts or time.time()
    for r in data.get("reservations", []):
        if r.get("venueId") != venue_id or r.get("tableId") != table_id:
            continue
        st = r.get("status")
        if st == "seated":
            return r
        if st == "held" and float(r.get("expiresAt", 0)) > now_ts:
            return r
        if st in ("confirmed", "paid_confirmed"):
            sched = float(r.get("scheduledAt") or r.get("createdAt") or now_ts)
            if abs(now_ts - sched) <= 5400:
                return r
    return None


def build_guest_safe_requests(data, venue_id, table_id):
    out = []
    for a in data.get("staffAlerts", []):
        if a.get("venueId") == venue_id and a.get("tableId") == table_id and a.get("requestType") in ("call_waiter", "new_order", "bill_request", "payment_problem"):
            out.append({
                "id": a["id"],
                "type": a["requestType"],
                "status": "On the way" if a.get("status") == "acknowledged" else "Waiter notified",
                "createdAt": a["createdAt"],
            })
    return sorted(out, key=lambda x: -x["createdAt"])[:15]


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

def kill_process_on_port(port):
    """Release port if held by a previous Python process on Windows."""
    try:
        import subprocess
        cmd = f'netstat -ano | findstr :{port}'
        output = subprocess.check_output(cmd, shell=True).decode('utf-8', errors='ignore')
        current_pid = os.getpid()
        for line in output.strip().split('\n'):
            if 'LISTENING' in line:
                parts = line.strip().split()
                pid = int(parts[-1])
                if pid != current_pid and pid > 0:
                    subprocess.run(f'taskkill /F /PID {pid}', shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(0.5)
    except Exception:
        pass

def open_in_chrome(url=f"http://{LOCAL_HOST}:{PORT}"):
    """Directly launches Google Chrome on Windows to the given URL (skipped on cloud/headless hosts)."""
    if os.environ.get("RENDER") or os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("NO_BROWSER") or os.name != "nt":
        return
    import subprocess

    def _open():
        time.sleep(0.6)
        chrome_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
        ]
        for cp in chrome_paths:
            if os.path.exists(cp):
                try:
                    subprocess.Popen([cp, url])
                    print(f"🌐 Directly opened in Google Chrome: {url}")
                    return
                except Exception:
                    pass
        try:
            subprocess.Popen(f'start chrome "{url}"', shell=True)
            print(f"🌐 Directly opened in Google Chrome: {url}")
            return
        except Exception:
            pass
        import webbrowser
        webbrowser.open(url)

    threading.Thread(target=_open, daemon=True).start()

def run_server():
    load_data()
    open_in_chrome(f"http://{LOCAL_HOST}:{PORT}")
    ReusableTCPServer.allow_reuse_address = True
    try:
        with ReusableTCPServer(("", PORT), DineDynamicHandler) as httpd:
            print(f"DineDynamic Server running live at http://{LOCAL_HOST}:{PORT} (fallback: http://localhost:{PORT})")
            print(f"Direct Google Chrome launcher active: http://{LOCAL_HOST}:{PORT}")
            httpd.serve_forever()
    except OSError as e:
        if "10048" in str(e):
            print(f"Port {PORT} is currently held. Automatically releasing old instance and starting fresh...")
            kill_process_on_port(PORT)
            try:
                with ReusableTCPServer(("", PORT), DineDynamicHandler) as httpd:
                    print(f"DineDynamic Server successfully started at http://{LOCAL_HOST}:{PORT}")
                    httpd.serve_forever()
            except Exception as e2:
                print(f"DineDynamic is ALREADY running and active at http://{LOCAL_HOST}:{PORT}")
        else:
            raise

if __name__ == "__main__":
    run_server()
