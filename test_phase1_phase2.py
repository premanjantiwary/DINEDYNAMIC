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
    d = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(url, data=d, headers=h, method=method)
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
        # Reset venues to enriched INITIAL_VENUES for deterministic experience/dietary testing
        data["venues"] = json.loads(json.dumps(server.INITIAL_VENUES))
        data["reservations"] = []
        data["idempotency"] = {}
        data["auditLogs"] = []
        tok_dev = server.generate_session_token("p12-dev", "dev")
        data["sessions"][tok_dev] = {"userId": "p12-dev", "role": "dev", "linkedVenueId": None}
        server.save_data(data)

        # 1. Idempotency on /api/reserve
        c1, r1 = req(f"{base}/api/reserve", "POST", {"venueId": "v1", "guestName": "Idem User"}, headers={"Idempotency-Key": "hold-key-1"})
        c2, r2 = req(f"{base}/api/reserve", "POST", {"venueId": "v1", "guestName": "Idem User"}, headers={"Idempotency-Key": "hold-key-1"})
        assert c1 == 200 and c2 == 200 and r1["reservation"]["id"] == r2["reservation"]["id"], (r1, r2)

        # 2. Idempotency on /api/payment/verify
        pay_body = {"venueId": "v1", "orderId": "ORD-IDEM-99", "payablePaise": 12000, "guestName": "Idem Payer"}
        c1, p1 = req(f"{base}/api/payment/verify", "POST", pay_body, headers={"Idempotency-Key": "pay-key-99"})
        c2, p2 = req(f"{base}/api/payment/verify", "POST", pay_body, headers={"Idempotency-Key": "pay-key-99"})
        assert c1 == 200 and c2 == 200 and p1["txnId"] == p2["txnId"]

        # 3. Audit Logs (dev-only)
        c_unauth, _ = req(f"{base}/api/dev/audit-logs")
        assert c_unauth == 401
        c_dev, logs_resp = req(f"{base}/api/dev/audit-logs", headers={"Authorization": f"Bearer {tok_dev}"})
        assert c_dev == 200
        actions = [l["action"] for l in logs_resp["logs"]]
        assert "TABLE_HOLD_CREATED" in actions and "PAYMENT_VERIFIED" in actions, actions

        # 4. Multi-Select Experience Filters (Mountain view + Rooftop -> v1 only)
        c, f_resp = req(f"{base}/api/venues?budget=30000&views=Mountain+view&seating=Rooftop")
        assert c == 200
        ids = [v["id"] for v in f_resp["venues"]]
        assert ids == ["v1"], f"Expected ['v1'], got {ids}"

        # 5. Dietary & Allergy Knapsack (vegOnly=true & excludeAllergens=dairy at budget=15000)
        # v1 dairy-free combo is Spicy Wai Wai Bowl (7000) + Iced Peach Lemonade (6000) = 13000 -> remaining 2000
        c, d_resp = req(f"{base}/api/venues?budget=15000&vegOnly=true&excludeAllergens=dairy")
        assert c == 200
        v1 = next(v for v in d_resp["venues"] if v["id"] == "v1")
        combo_items = [it["name"] for it in v1["optimalCombo"]["items"]]
        assert "Mountain Cheese Maggi" not in combo_items and "Kulhad Masala Chai" not in combo_items, combo_items
        assert v1["optimalCombo"]["totalCostPaise"] == 13000
        assert v1["remainingBudgetPaise"] == 2000

        print("ALL PHASE 1 & PHASE 2 TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
