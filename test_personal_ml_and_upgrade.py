import base64
import io
import json
import os
import threading
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from PIL import Image, ImageDraw, ImageFont
import db
import ml_engine
import server

def make_req(url, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def make_menu_png_base64():
    img = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    lines = [
        "CAFE MENU",
        "Butter Chicken            240",
        "Kulhad Masala Chai         40",
        "Peri Peri Fries            90",
        "Chocolate Brownie         110",
        "GST 5% Extra",
    ]
    y = 40
    for ln in lines:
        draw.text((60, y), ln, fill="black", font=font)
        y += 65
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

def run_tests():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    orig_data = server.load_data()
    try:
        # 1. SQLite DB exists
        assert os.path.exists(db.DB_PATH), "dinedynamic.db should exist"

        # 2. Personal ML Model exists & trained on 1000+ samples
        _, meta = ml_engine.get_dish_model()
        assert meta.get("sampleCount", 0) >= 1000 and meta.get("accuracy", 0) >= 0.9, meta

        # 3. Scan synthetic PNG menu image via Personal ML OCR + Classifier
        img_b64 = make_menu_png_base64()
        code, presp = make_req(f"{base}/api/owner/parse-menu", "POST", {
            "fileName": "cafe_menu.png",
            "fileType": "image/png",
            "fileData": img_b64
        })
        assert code == 200 and presp.get("scannerMode") == "dinedynamic_personal_ml", presp
        names = [d["name"].lower() for d in presp.get("dishes", [])]
        assert any("butter chicken" in n for n in names), f"Expected Butter Chicken in {names}"
        assert any("chai" in n for n in names), f"Expected Chai in {names}"
        assert not any("gst" in n for n in names), f"Noise line GST should be filtered: {names}"

        # 4. Time-Slot Scheduling (future slot does not block right-now freeTables)
        data = server.load_data()
        data["reservations"] = []
        v_id = data["venues"][0]["id"]
        tok_owner = server.generate_session_token("upg-owner-1", "owner")
        data.setdefault("sessions", {})
        data["sessions"][tok_owner] = {"userId": "upg-owner-1", "role": "owner", "linkedVenueId": v_id}
        data["payments"].append({
            "orderId": "ORD-UPG-1", "venueId": v_id, "billPaise": 50000,
            "discountPaise": 7500, "platformFeePaise": 2000, "status": "paid"
        })
        server.save_data(data)

        code, v1 = make_req(f"{base}/api/venues?budget=50000")
        free_before = next(v for v in v1["venues"] if v["id"] == v_id)["liveAvailability"]["freeTables"]

        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        code, sresp = make_req(f"{base}/api/reserve", "POST", {
            "venueId": v_id, "guestName": "Future Guest", "partySize": 2,
            "slotMode": "scheduled", "scheduledDate": tomorrow, "scheduledTime": "20:00"
        })
        assert code == 200 and sresp["reservation"]["slotMode"] == "scheduled", sresp

        code, v2 = make_req(f"{base}/api/venues?budget=50000")
        free_after = next(v for v in v2["venues"] if v["id"] == v_id)["liveAvailability"]["freeTables"]
        assert free_after == free_before, f"Future slot should not reduce right-now freeTables ({free_before} vs {free_after})"

        # 5. Owner Earnings & Payouts
        code, unauth = make_req(f"{base}/api/owner/earnings")
        assert code == 403
        code, eresp = make_req(f"{base}/api/owner/earnings", token=tok_owner)
        assert code == 200 and eresp["grossFoodPaise"] >= 50000 and eresp["netCafeEarningsPaise"] >= 42500, eresp

        print("ALL PERSONAL ML, SQLITE, TIME-SLOT & EARNINGS TESTS PASSED!")
    finally:
        server.save_data(orig_data)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
