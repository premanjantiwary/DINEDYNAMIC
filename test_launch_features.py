import json
import threading
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
import server

def make_req(url, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def run_tests():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    orig_data = server.load_data()
    try:
        data = server.load_data()
        data["reservations"] = []
        venue = data["venues"][0]
        v_id = venue["id"]

        # Configure Happy Hour active right now
        now_dt = datetime.now()
        venue["happyHourConfig"] = {
            "enabled": True,
            "startTime": (now_dt - timedelta(minutes=10)).strftime("%H:%M"),
            "endTime": (now_dt + timedelta(minutes=20)).strftime("%H:%M"),
            "discountPercent": 30,
            "minSpendPaise": 5000
        }

        tok_owner = server.generate_session_token("launch-owner-1", "owner")
        data.setdefault("sessions", {})
        data["sessions"][tok_owner] = {"userId": "launch-owner-1", "role": "owner", "linkedVenueId": v_id}
        server.save_data(data)

        # 1. Legal page served
        code, html = make_req(f"{base}/legal.html")
        assert code == 200 and "Cancellation & No-Show Refund Policy" in html

        # 2. Live Crowd / Seat Meter + Happy Hour in /api/venues
        code, vresp = make_req(f"{base}/api/venues?budget=50000")
        assert code == 200
        v_pub = next(v for v in vresp["venues"] if v["id"] == v_id)
        initial_free = v_pub["liveAvailability"]["freeTables"]
        assert v_pub["effectiveDiscount"]["isHappyHour"] is True
        assert v_pub["effectiveDiscount"]["discountPercent"] == 30

        # 3. Calculate bill applies 30% Happy Hour discount
        code, bresp = make_req(f"{base}/api/order/calculate-bill", "POST", {
            "venueId": v_id,
            "items": [{"name": "Test Dish", "qty": 1, "pricePaise": 20000}],
            "partySize": 2
        })
        assert code == 200 and bresp["discountPercent"] == 30 and bresp["discountPaise"] == 6000, bresp

        # 4. Reserve table -> freeTables drops by 1
        code, rresp = make_req(f"{base}/api/reserve", "POST", {"venueId": v_id, "guestName": "Riya", "partySize": 2})
        assert code == 200
        res_id = rresp["reservation"]["id"]
        otp = rresp["checkInOtp"]

        code, vresp2 = make_req(f"{base}/api/venues?budget=50000")
        v_pub2 = next(v for v in vresp2["venues"] if v["id"] == v_id)
        assert v_pub2["liveAvailability"]["freeTables"] == initial_free - 1

        # 5. Unseated diner cannot review (403)
        code, rev_fail = make_req(f"{base}/api/venues/review", "POST", {
            "venueId": v_id, "reservationId": res_id, "rating": 5, "comment": "Nice"
        })
        assert code == 403 and "VERIFIED_DINER_REQUIRED" in rev_fail.get("error", "")

        # 6. Owner checks in guest via OTP -> now seated -> Verified Diner review succeeds
        code, cresp = make_req(f"{base}/api/owner/verify-checkin", "POST", {"otp": otp}, token=tok_owner)
        assert code == 200
        code, rev_ok = make_req(f"{base}/api/venues/review", "POST", {
            "venueId": v_id, "reservationId": res_id, "rating": 5, "comment": "Fast prep!"
        })
        assert code == 200 and rev_ok["review"]["verifiedDiner"] is True

        # Duplicate review blocked (409)
        code, rev_dup = make_req(f"{base}/api/venues/review", "POST", {
            "venueId": v_id, "reservationId": res_id, "rating": 4, "comment": "Again"
        })
        assert code == 409

        # 7. Cancellation & No-Show Refund Policy
        code, r2 = make_req(f"{base}/api/reserve", "POST", {"venueId": v_id, "guestName": "Aman", "partySize": 2})
        assert code == 200
        r2_id = r2["reservation"]["id"]
        code, can_resp = make_req(f"{base}/api/reservation/cancel", "POST", {"reservationId": r2_id})
        assert code == 200 and can_resp["refundStatus"] == "full_refund_eligible" and can_resp["refundPercent"] == 100

        # Simulate expired hold -> no-show forfeiture
        d_now = server.load_data()
        for r in d_now["reservations"]:
            if r["id"] == r2_id:
                r["status"] = "held"
                r["expiresAt"] = time.time() - 60
        server.save_data(d_now)
        code, sresp = make_req(f"{base}/api/reservation/status?id={r2_id}")
        assert code == 200 and sresp["reservation"]["status"] == "expired"
        assert sresp["reservation"]["refundStatus"] == "forfeited_to_cafe" and sresp["reservation"]["refundPercent"] == 0

        print("ALL LAUNCH FEATURE TESTS PASSED!")
    finally:
        server.save_data(orig_data)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
