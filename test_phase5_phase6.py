import hashlib
import hmac
import json
import threading
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
import server

def req(url, method="GET", body=None, headers=None):
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(url, data=raw, headers=h, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def run_tests():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    orig = server.load_data()
    try:
        data = server.load_data()
        v_id = data["venues"][0]["id"]
        tok_v1 = server.generate_session_token("p56-o1", "owner")
        data["sessions"][tok_v1] = {"userId": "p56-o1", "role": "owner", "linkedVenueId": v_id}
        server.save_data(data)

        # 1. Item-Wise Split Bill
        c, sp = req(f"{base}/api/split/create", "POST", {
            "venueId": v_id, "venueName": "First Gear", "payerName": "Host",
            "totalPaise": 20000, "splitMode": "item_wise", "includePayer": True,
            "friends": [
                {"name": "Riya", "phone": "9876543210", "items": [{"name": "Maggi", "qty": 1, "pricePaise": 8000}]}
            ]
        })
        assert c == 200 and sp["split"]["participants"][0]["sharePaise"] == 8000 and sp["split"]["payerSharePaise"] == 12000, sp
        split_id = sp["split"]["splitId"]
        pt_id = sp["split"]["participants"][0]["id"]

        # 2. Webhook Signature Validation + Idempotency + Failed Payment
        wh_body = {"eventId": "evt-1", "event": "payment.captured", "splitId": split_id, "participantId": pt_id}
        c_bad, _ = req(f"{base}/api/payment/webhook", "POST", wh_body, headers={"X-Razorpay-Signature": "bad_sig"})
        assert c_bad == 401

        raw_bytes = json.dumps(wh_body).encode("utf-8")
        sig = hmac.new(b"dd-webhook-test-secret", raw_bytes, hashlib.sha256).hexdigest()
        c_ok, wh1 = req(f"{base}/api/payment/webhook", "POST", wh_body, headers={"X-Razorpay-Signature": sig})
        assert c_ok == 200 and wh1["duplicate"] is False

        # Duplicate webhook returns duplicate=True
        c_dup, wh2 = req(f"{base}/api/payment/webhook", "POST", wh_body, headers={"X-Razorpay-Signature": sig})
        assert c_dup == 200 and wh2["duplicate"] is True

        # Split status now shows participant paid
        c_st, st = req(f"{base}/api/split/status?splitId={split_id}")
        assert c_st == 200 and st["split"]["participants"][0]["status"] == "paid"

        # 3. Calculate Bill with 20% optional advance
        c_b, b20 = req(f"{base}/api/order/calculate-bill", "POST", {
            "venueId": v_id, "items": [{"name": "Maggi", "qty": 1, "pricePaise": 8000}], "depositPercent": 20
        })
        assert c_b == 200 and b20["depositPercent"] == 20 and b20["depositPaise"] + b20["balancePaise"] == b20["finalTotalPaise"]

        # 4. Pre-arrival GPS-only auto-start blocked; confirmed prep + delay + owner confirm-items succeed
        c_r, res = req(f"{base}/api/reserve", "POST", {"venueId": v_id, "guestName": "PreGuest"})
        res_id = res["reservation"]["id"]

        c_gps, _ = req(f"{base}/api/order/trigger-prep", "POST", {
            "reservationId": res_id, "gpsProximityOnly": True, "customerConfirmed": False
        })
        assert c_gps == 400

        c_pr, _ = req(f"{base}/api/order/trigger-prep", "POST", {
            "reservationId": res_id, "etaMinutes": 12, "customerConfirmed": True
        })
        assert c_pr == 200

        c_dl, dl = req(f"{base}/api/order/report-delay", "POST", {"reservationId": res_id, "delayMinutes": 15})
        assert c_dl == 200 and dl["newEtaMinutes"] == 27 and dl["reservation"]["travelDelayed"] is True

        c_ci, ci = req(f"{base}/api/owner/confirm-items", "POST", {"reservationId": res_id}, headers={"Authorization": f"Bearer {tok_v1}"})
        assert c_ci == 200 and ci["reservation"]["itemsConfirmedByCafe"] is True

        print("ALL PHASE 5 & PHASE 6 TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
