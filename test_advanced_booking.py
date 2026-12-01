import json
import threading
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta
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
        data["reservations"] = []
        tok_owner = server.generate_session_token("adv-owner", "owner")
        data["sessions"][tok_owner] = {"userId": "adv-owner", "role": "owner", "linkedVenueId": v_id}
        server.save_data(data)

        # 1. Owner configures custom tables & seating categories
        custom_tables = [
            {"tableId": "T-01", "tableNum": 1, "capacity": 2, "seatingCategory": "Window Side", "isBlocked": False},
            {"tableId": "T-02", "tableNum": 2, "capacity": 4, "seatingCategory": "Corner", "isBlocked": False},
            {"tableId": "T-03", "tableNum": 3, "capacity": 6, "seatingCategory": "Rooftop", "isBlocked": False},
        ]
        c, ts = req(f"{base}/api/owner/tables/save", "POST", {"tables": custom_tables}, token=tok_owner)
        assert c == 200 and ts["tableConfig"]["totalTables"] == 3

        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        # 2. Availability slots for partySize=4 excludes 2-seater T-01
        c, av = req(f"{base}/api/booking/availability?venueId={v_id}&date={tomorrow}&partySize=4&durationMinutes=60")
        assert c == 200 and len(av["slots"]) > 0
        assert av["slots"][0]["availableCount"] == 2  # T-02 and T-03

        # 3. Hold specific table T-01 (Window Side) for 5 mins
        c, h1 = req(f"{base}/api/reserve", "POST", {
            "venueId": v_id, "guestName": "Guest A", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "19:00", "partySize": 2,
            "tableId": "T-01", "holdMinutes": 5
        })
        assert c == 200 and h1["tableId"] == "T-01"
        res1_id = h1["reservation"]["id"]

        # Simultaneous hold on T-01 rejected (409)
        c_dup, _ = req(f"{base}/api/reserve", "POST", {
            "venueId": v_id, "guestName": "Guest B", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "19:00", "partySize": 2,
            "tableId": "T-01", "holdMinutes": 5
        })
        assert c_dup == 409

        # Requesting Window Side when T-01 is held -> 409 SEATING_UNAVAILABLE + alternatives
        c_alt, alt_resp = req(f"{base}/api/reserve", "POST", {
            "venueId": v_id, "guestName": "Guest C", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "19:00", "partySize": 2,
            "seatingPref": "Window Side"
        })
        assert c_alt == 409 and "alternatives" in alt_resp and "Corner" in alt_resp["alternatives"], alt_resp

        # 4. Table Map shows T-01 as 'held', T-02 & T-03 as 'available'
        c_tm, tm = req(f"{base}/api/booking/table-map?venueId={v_id}&date={tomorrow}&time=19:00&partySize=2&seatingCategory=Window+Side")
        assert c_tm == 200 and tm["preferredAvailable"] is False
        st_map = {t["tableId"]: t["status"] for t in tm["tables"]}
        assert st_map["T-01"] == "held" and st_map["T-02"] == "available"

        # 5. Confirm held booking -> status becomes 'confirmed'
        c_cf, cf = req(f"{base}/api/reservation/confirm", "POST", {"reservationId": res1_id})
        assert c_cf == 200 and cf["reservation"]["status"] == "confirmed"

        # 6. Expired hold cannot be confirmed (410 HOLD_EXPIRED)
        c_h2, h2 = req(f"{base}/api/reserve", "POST", {
            "venueId": v_id, "guestName": "Expiring", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "19:00", "partySize": 2,
            "tableId": "T-02", "holdMinutes": 5
        })
        assert c_h2 == 200
        d_now = server.load_data()
        for r in d_now["reservations"]:
            if r["id"] == h2["reservation"]["id"]:
                r["expiresAt"] = time.time() - 10
        server.save_data(d_now)
        c_exp, _ = req(f"{base}/api/reservation/confirm", "POST", {"reservationId": h2["reservation"]["id"]})
        assert c_exp == 410

        # 7. Owner blocks T-03 -> table-map marks T-03 as 'blocked'
        c_blk, _ = req(f"{base}/api/owner/tables/toggle-block", "POST", {"tableId": "T-03", "isBlocked": True}, token=tok_owner)
        assert c_blk == 200
        c_tm2, tm2 = req(f"{base}/api/booking/table-map?venueId={v_id}&date={tomorrow}&time=19:00&partySize=2")
        st_map2 = {t["tableId"]: t["status"] for t in tm2["tables"]}
        assert st_map2["T-03"] == "blocked"

        print("ALL ADVANCED BOOKING, TABLE MAP & HOLD->CONFIRM TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
