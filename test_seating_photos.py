import base64
import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
import server

BASE = ""


def req(path, method="GET", body=None, headers=None):
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            raw = resp.read()
            ct = resp.headers.get("Content-Type", "")
            if "application/json" in ct:
                return resp.status, json.loads(raw.decode("utf-8"))
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


def make_valid_png_b64():
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
        b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def make_valid_webp_b64():
    webp_bytes = b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00" + b"\x00" * 24
    return "data:image/webp;base64," + base64.b64encode(webp_bytes).decode("ascii")


def main():
    global BASE
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    BASE = f"http://127.0.0.1:{port}"

    orig = server.load_data()
    try:
        data = server.load_data()
        data["venues"] = json.loads(json.dumps(server.INITIAL_VENUES))
        data["reservations"] = []
        tok_dev = server.generate_session_token("seating-dev", "dev")
        data["sessions"][tok_dev] = {"userId": "seating-dev", "role": "dev"}
        server.save_data(data)

        print("1. Verify unauthenticated owner endpoints are blocked (401/403)...")
        st, res = req("/api/owner/seating-areas")
        assert st in (401, 403), f"Expected 401/403, got {st}"

        owner_hdrs = {"Authorization": f"Bearer {tok_dev}"}

        print("2. Save seating area metadata & map tables T-01, T-02 to Window Side...")
        st, res = req("/api/owner/seating-areas/save", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "areaName": "Himalayan Glass Window Row",
            "description": "Sunlit 2-4 seater tables with mountain views.",
            "tableIds": ["T-01", "T-02"],
            "capacityRange": "2-4 guests",
            "isAvailable": True,
            "isPremium": True,
            "extraChargeRupees": 150
        }, owner_hdrs)
        assert st == 200 and res.get("success"), f"Save failed: {res}"

        print("3. Verify invalid file type & invalid magic bytes are rejected (400)...")
        st, res = req("/api/owner/seating-areas/upload-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "fileName": "malware.exe",
            "dataUrl": make_valid_png_b64()
        }, owner_hdrs)
        assert st == 400 and "INVALID_FILE_TYPE" in res.get("error", ""), f"Expected 400 invalid type, got {st} {res}"

        bad_bytes_b64 = "data:image/png;base64," + base64.b64encode(b"NOT_AN_IMAGE_AT_ALL_0123456789_0123456789").decode("ascii")
        st, res = req("/api/owner/seating-areas/upload-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "fileName": "fake.png",
            "dataUrl": bad_bytes_b64
        }, owner_hdrs)
        assert st == 400 and "INVALID_IMAGE_BYTES" in res.get("error", ""), f"Expected 400 invalid bytes, got {st} {res}"

        print("4. Upload multiple valid photos (PNG + WebP) to Window Side...")
        st, res1 = req("/api/owner/seating-areas/upload-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "fileName": "window_01.png",
            "dataUrl": make_valid_png_b64(),
            "caption": "Morning light at T-01"
        }, owner_hdrs)
        assert st == 200 and res1.get("success"), f"Upload 1 failed: {res1}"
        p1_id = res1["photo"]["id"]
        p1_url = res1["photo"]["url"]

        st, res2 = req("/api/owner/seating-areas/upload-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "fileName": "window_02.webp",
            "dataUrl": make_valid_webp_b64(),
            "caption": "Evening view at T-02",
            "isPrimary": True
        }, owner_hdrs)
        assert st == 200 and res2.get("success"), f"Upload 2 failed: {res2}"
        p2_id = res2["photo"]["id"]

        print("5. Verify uploaded photo is served statically from disk (HTTP 200)...")
        st, raw = req(p1_url)
        assert st == 200 and raw.startswith(b"\x89PNG"), f"Static serve failed: {st}"

        print("6. Edit caption, set primary cover, and delete first photo...")
        st, res = req("/api/owner/seating-areas/photo-action", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "photoId": p2_id,
            "action": "edit_caption",
            "caption": "Updated Sunset View"
        }, owner_hdrs)
        assert st == 200 and any(p["caption"] == "Updated Sunset View" for p in res["photos"])

        st, res = req("/api/owner/seating-areas/photo-action", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "photoId": p1_id,
            "action": "delete"
        }, owner_hdrs)
        assert st == 200 and all(p["id"] != p1_id for p in res["photos"])
        abs_deleted = os.path.join(os.path.dirname(__file__), "public", p1_url.lstrip("/").replace("/", os.sep))
        assert not os.path.exists(abs_deleted), "Deleted photo file should be removed from disk"

        print("7. Verify customer GET /api/seating-areas & report/admin verify...")
        st, res = req("/api/seating-areas?venueId=v2")
        assert st == 200 and res.get("success")
        win = next((a for a in res["seatingAreas"] if a["category"] == "Window Side"), None)
        assert win and win["areaName"] == "Himalayan Glass Window Row"
        assert win["extraChargeRupees"] == 150
        assert "T-01" in win["tableIds"] and "T-02" in win["tableIds"]
        assert win["photoSourceBadge"] == "Restaurant Uploaded Photos"
        assert len(win["photos"]) == 1 and win["photos"][0]["id"] == p2_id

        st, rep = req("/api/seating-areas/report-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "photoId": p2_id,
            "reason": "Testing outdated photo report"
        })
        assert st == 200 and rep["reportCount"] >= 1

        st, ver = req("/api/admin/seating-areas/verify-photo", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "verified": True
        }, owner_hdrs)
        assert st == 200 and ver["verified"] is True

        print("8. Verify booking integration with seatingChargeRupees & seatingStatus...")
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        st, book = req("/api/reserve", "POST", {
            "venueId": "v2",
            "guestName": "Seating Photo Tester",
            "phone": "9876543210",
            "slotMode": "scheduled",
            "scheduledDate": tomorrow,
            "scheduledTime": "18:00",
            "durationMinutes": 60,
            "partySize": 2,
            "seatingPref": "Window Side",
            "alternativeSeating": "Corner",
            "tableId": "T-01",
            "holdMinutes": 5
        })
        assert st == 200 and book.get("success"), f"Booking failed: {book}"
        r = book["reservation"]
        assert r["seatingStatus"] == "confirmed_table"
        assert r["seatingChargeRupees"] == 150
        assert r["alternativeSeating"] == "Corner"

        req("/api/owner/seating-areas/photo-action", "POST", {
            "venueId": "v2",
            "category": "Window Side",
            "photoId": p2_id,
            "action": "delete"
        }, owner_hdrs)

        print("ALL SEATING PHOTO GALLERY & VISUAL SELECTION TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()


if __name__ == "__main__":
    main()
