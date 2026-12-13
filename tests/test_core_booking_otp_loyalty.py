"""Focused regression tests for Booking, Table Holds, OTP Verification, Loyalty Stamps, and Server-Side Payment Totals."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import server


def req(url, method="GET", body=None, token=None, cookie=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if cookie:
        headers["Cookie"] = cookie
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8")), resp.headers.get("Set-Cookie", "")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8")), ""


def run_tests():
    orig = server.load_data()
    orig_live_mode = server.LIVE_AUTH_MODE
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    try:
        # 1. OTP Verification + Lockout
        server.LIVE_AUTH_MODE = False
        c_send, send_resp, _ = req(f"{base}/api/auth/send-otp", "POST", {"identifier": "cleanup_tester@dinedynamic.local"})
        otp_code = send_resp.get("demoCode") or send_resp.get("devOtp")
        assert c_send == 200 and otp_code, send_resp

        c_bad, _, _ = req(f"{base}/api/auth/verify-otp", "POST", {"identifier": "cleanup_tester@dinedynamic.local", "otp": "000000"})
        assert c_bad == 400

        c_ok, ok_resp, cookie = req(f"{base}/api/auth/verify-otp", "POST", {
            "identifier": "cleanup_tester@dinedynamic.local",
            "otp": otp_code,
            "name": "Cleanup Tester"
        })
        assert c_ok == 200 and ok_resp["success"] is True, ok_resp
        user_token = ok_resp["token"]

        # 2. Double-Booking Prevention & Table Hold Expiry
        def try_hold(idx):
            return req(f"{base}/api/reserve", "POST", {
                "venueId": "v2", "guestName": f"Cleanup-{idx}", "phone": "9876543210",
                "slotMode": "scheduled", "scheduledDate": tomorrow, "scheduledTime": "18:00",
                "partySize": 2, "tableId": "T-01", "holdMinutes": 5
            })

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(try_hold, range(10)))
        codes = [r[0] for r in results]
        assert codes.count(200) == 1 and codes.count(409) == 9, codes
        win_res = [r[1]["reservation"] for r in results if r[0] == 200][0]
        assert len(str(win_res["checkInOtp"])) == 4

        # Expire hold -> confirm must fail with 410
        d = server.load_data()
        for r in d["reservations"]:
            if r["id"] == win_res["id"]:
                r["expiresAt"] = time.time() - 5
        server.save_data(d)
        c_exp, _, _ = req(f"{base}/api/reservation/confirm", "POST", {"reservationId": win_res["id"]})
        assert c_exp == 410

        # 3. Loyalty Points & Stamps (Only OTP-verified 'seated' visits count)
        c_p0, p0, _ = req(f"{base}/api/passport", token=user_token)
        assert c_p0 == 200 and p0["passport"]["rewardPoints"] == 0 and len(p0["passport"]["stamps"]) == 0

        # Hold + Confirm + Seat via owner check-in OTP
        c_h2, h2, _ = req(f"{base}/api/reserve", "POST", {
            "venueId": "v2", "guestName": "Cleanup Tester", "phone": "9876543210",
            "slotMode": "scheduled", "scheduledDate": tomorrow, "scheduledTime": "20:00",
            "partySize": 2, "tableId": "T-02", "holdMinutes": 5
        })
        assert c_h2 == 200
        res_id = h2["reservation"]["id"]
        c_cf, _, _ = req(f"{base}/api/reservation/confirm", "POST", {"reservationId": res_id})
        assert c_cf == 200

        d2 = server.load_data()
        for r in d2["reservations"]:
            if r["id"] == res_id:
                r["status"] = "seated"
                r["seatedAt"] = time.time()
                r["orderItems"] = [{"name": "Artisanal Garlic Toast", "qty": 1, "pricePaise": 6000}]
                r["paidPaise"] = 6000
        server.save_data(d2)

        c_p1, p1, _ = req(f"{base}/api/passport", token=user_token)
        assert c_p1 == 200 and p1["passport"]["rewardPoints"] >= 50, p1
        assert len(p1["passport"]["stamps"]) == 1 and p1["passport"]["stamps"][0]["visitCount"] == 1
        assert p1["passport"]["nextTier"] == "Foodie"

        # 4. Server-side Payment Verification ignores tampered client totals
        c_pay, pay, _ = req(f"{base}/api/payment/verify", "POST", {
            "venueId": "v2",
            "orderId": f"ORD-{int(time.time())}",
            "payablePaise": 100,  # tampered ₹1
            "finalTotalPaise": 100,
            "depositPercent": 100,
            "items": [{"name": "Artisanal Garlic Toast", "qty": 2}]  # real subtotal = ₹120 (12000 paise)
        })
        paid_total = (pay.get("paymentRecord") or {}).get("finalTotalPaise") or 0
        assert c_pay == 200 and paid_total == 14000, pay

        print("ALL CORE BOOKING, HOLD EXPIRY, OTP, LOYALTY & PAYMENT VERIFICATION TESTS PASSED!")
    finally:
        server.LIVE_AUTH_MODE = orig_live_mode
        server.save_data(orig)
        httpd.shutdown()


if __name__ == "__main__":
    run_tests()
