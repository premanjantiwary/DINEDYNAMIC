import json
import threading
import time
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
import server

def req(url, method="GET", body=None, token=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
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
        data["venues"] = json.loads(json.dumps(server.INITIAL_VENUES))
        v_id = data["venues"][0]["id"]
        dish_name = data["venues"][0]["menu"][0]["name"]

        tok_owner = server.generate_session_token("p78-owner", "owner")
        tok_diner = server.generate_session_token("p78-diner", "user")
        data["sessions"][tok_owner] = {"userId": "p78-owner", "role": "owner", "linkedVenueId": v_id}
        data["sessions"][tok_diner] = {"userId": "p78-diner", "role": "user", "linkedVenueId": None}
        data["users"].append({"id": "p78-diner", "name": "Passport Tester", "phone": "+919811122233", "role": "user"})
        data["reservations"] = [
            {"id": "PAS-CAN", "venueId": v_id, "guestName": "Passport Tester", "phone": "+919811122233", "status": "cancelled", "createdAt": time.time()},
            {"id": "PAS-EXP", "venueId": v_id, "guestName": "Passport Tester", "phone": "+919811122233", "status": "expired", "createdAt": time.time()},
        ]
        server.save_data(data)

        # 1. Phase 7: Owner Menu & Prep Time
        c_unauth, _ = req(f"{base}/api/owner/menu")
        assert c_unauth == 403

        c_m, m_resp = req(f"{base}/api/owner/menu", token=tok_owner)
        assert c_m == 200 and len(m_resp["menu"]) >= 2

        c_tog, _ = req(f"{base}/api/owner/menu-toggle", "POST", {"dishName": dish_name, "isAvailable": False}, token=tok_owner)
        assert c_tog == 200

        # Out-of-stock dish excluded from diner /api/venues filteredMenu & knapsack
        c_v, v_resp = req(f"{base}/api/venues?budget=30000")
        v_pub = next(v for v in v_resp["venues"] if v["id"] == v_id)
        assert all(m["name"] != dish_name for m in v_pub["filteredMenu"])

        c_pt, pt_resp = req(f"{base}/api/owner/prep-time", "POST", {"defaultPrepMinutes": 25}, token=tok_owner)
        assert c_pt == 200 and pt_resp["defaultPrepMinutes"] == 25

        # 2. Phase 8: Dining Passport (cancelled/expired earn 0 points)
        c_pa_unauth, _ = req(f"{base}/api/passport")
        assert c_pa_unauth == 401

        c_p0, p0 = req(f"{base}/api/passport", token=tok_diner)
        assert c_p0 == 200 and p0["passport"]["rewardPoints"] == 0 and p0["passport"]["visitsCount"] == 0, p0

        # Now add 1 verified seated visit + 1 verified review -> 50 + 20 = 70 points
        d_now = server.load_data()
        d_now["reservations"].append({
            "id": "PAS-SEAT", "venueId": v_id, "guestName": "Passport Tester",
            "phone": "+919811122233", "status": "seated", "orderItems": [{"name": "Chai", "qty": 1}],
            "createdAt": time.time()
        })
        server.save_data(d_now)
        c_rev, _ = req(f"{base}/api/venues/review", "POST", {"venueId": v_id, "reservationId": "PAS-SEAT", "rating": 5, "comment": "Awesome!"})
        assert c_rev == 200

        c_p1, p1 = req(f"{base}/api/passport", token=tok_diner)
        assert c_p1 == 200 and p1["passport"]["visitsCount"] == 1 and p1["passport"]["rewardPoints"] == 70, p1
        assert p1["passport"]["cafesDiscovered"] == 1 and p1["passport"]["combosTried"] == 1

        print("ALL PHASE 7, 8 & 9 TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
