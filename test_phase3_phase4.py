import json
import threading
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
        data["venues"][0]["tableConfig"] = {"totalTables": 1}
        data["reservations"] = []
        data["waitlist"] = []
        data["groups"] = []
        tok_v1 = server.generate_session_token("p34-o1", "owner")
        tok_v2 = server.generate_session_token("p34-o2", "owner")
        data["sessions"][tok_v1] = {"userId": "p34-o1", "role": "owner", "linkedVenueId": "v1"}
        data["sessions"][tok_v2] = {"userId": "p34-o2", "role": "owner", "linkedVenueId": "v2"}
        server.save_data(data)

        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        # 1. Book 120-min slot at 20:00 on 1-table venue -> 21:00 overlaps (409), 22:30 succeeds (200)
        c, r1 = req(f"{base}/api/reserve", "POST", {
            "venueId": "v1", "guestName": "Aarav", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "20:00", "durationMinutes": 120,
            "specialRequests": "Window table"
        })
        assert c == 200 and r1["reservation"]["durationMinutes"] == 120
        res1_id = r1["reservation"]["id"]

        c_ov, _ = req(f"{base}/api/reserve", "POST", {
            "venueId": "v1", "guestName": "Overlap", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "21:00", "durationMinutes": 60
        })
        assert c_ov == 409

        c_ok, r2 = req(f"{base}/api/reserve", "POST", {
            "venueId": "v1", "guestName": "Late", "slotMode": "scheduled",
            "scheduledDate": tomorrow, "scheduledTime": "22:30", "durationMinutes": 60
        })
        assert c_ok == 200

        # 2. Reschedule r2 to 18:00
        c_rs, rs_resp = req(f"{base}/api/reservation/reschedule", "POST", {
            "reservationId": r2["reservation"]["id"],
            "scheduledDate": tomorrow, "scheduledTime": "18:00", "durationMinutes": 60
        })
        assert c_rs == 200 and "06:00 PM" in rs_resp["reservation"]["timeSlot"], rs_resp

        # 3. Waitlist + Auto-Promote on cancel
        c_wl, wl = req(f"{base}/api/reservation/waitlist", "POST", {
            "venueId": "v1", "guestName": "Waiter", "phone": "9999999999", "partySize": 2
        })
        assert c_wl == 200 and wl["position"] == 1
        c_can, can_resp = req(f"{base}/api/reservation/cancel", "POST", {"reservationId": r2["reservation"]["id"]})
        assert c_can == 200 and can_resp["waitlistPromoted"]["guestName"] == "Waiter"

        # 4. Owner Accept / Reject (with venue isolation)
        c_forb, _ = req(f"{base}/api/owner/booking-decision", "POST", {"reservationId": res1_id, "decision": "accept"}, token=tok_v2)
        assert c_forb == 403
        c_acc, acc = req(f"{base}/api/owner/booking-decision", "POST", {"reservationId": res1_id, "decision": "accept"}, token=tok_v1)
        assert c_acc == 200 and acc["reservation"]["status"] == "confirmed"

        # 5. Group Dining Session + Cart
        c_gc, gc = req(f"{base}/api/group/create", "POST", {
            "venueId": "v1", "organiserName": "Host", "date": tomorrow,
            "time": "19:30", "guestLimit": 2, "budgetPerPersonPaise": 15000
        })
        assert c_gc == 200
        gid = gc["group"]["groupId"]
        tok = gc["group"]["inviteToken"]
        host_pid = gc["participantId"]

        c_gj, gj = req(f"{base}/api/group/join", "POST", {"inviteToken": tok, "name": "Friend 1"})
        assert c_gj == 200
        f1_pid = gj["participantId"]

        c_full, _ = req(f"{base}/api/group/join", "POST", {"inviteToken": tok, "name": "Friend 2"})
        assert c_full == 409

        # Invalid dish rejected (never invent prices)
        c_bad, _ = req(f"{base}/api/group/cart", "POST", {
            "groupId": gid, "participantId": f1_pid, "items": [{"name": "Fake Dish", "qty": 1}]
        })
        assert c_bad == 400

        # Valid dish cart update
        c_cart, cart = req(f"{base}/api/group/cart", "POST", {
            "groupId": gid, "participantId": f1_pid,
            "items": [{"name": "Mountain Cheese Maggi", "qty": 1}, {"name": "Kulhad Masala Chai", "qty": 1}]
        })
        assert c_cart == 200 and cart["participant"]["totalPaise"] == 12000 and cart["withinBudget"] is True and cart["remainingPaise"] == 3000

        # Host cannot leave; Friend can leave
        c_hl, _ = req(f"{base}/api/group/leave", "POST", {"groupId": gid, "participantId": host_pid})
        assert c_hl == 400
        c_fl, _ = req(f"{base}/api/group/leave", "POST", {"groupId": gid, "participantId": f1_pid})
        assert c_fl == 200

        # 5. Group Plan with 3-Venue Vote
        c_gp, gp = req(f"{base}/api/group/plan", "POST", {
            "organiserName": "Planner", "date": tomorrow, "time": "19:30", "guestLimit": 5, "budgetPerPersonPaise": 25000
        })
        assert c_gp == 200 and len(gp["group"]["shortlistedVenues"]) >= 2, gp
        pgid = gp["group"]["groupId"]
        ptok = gp["group"]["inviteToken"]
        p_host = gp["participantId"]
        second_vid = gp["group"]["shortlistedVenues"][1]["venueId"]

        c_pj, pj = req(f"{base}/api/group/join", "POST", {"inviteToken": ptok, "name": "Voter 2"})
        assert c_pj == 200
        p_v2 = pj["participantId"]

        c_vt1, _ = req(f"{base}/api/group/vote", "POST", {"groupId": pgid, "participantId": p_v2, "venueId": second_vid})
        c_vt2, _ = req(f"{base}/api/group/vote", "POST", {"groupId": pgid, "participantId": p_host, "venueId": second_vid})
        assert c_vt1 == 200 and c_vt2 == 200

        c_fin, fin = req(f"{base}/api/group/finalize-vote", "POST", {"groupId": pgid})
        assert c_fin == 200 and fin["winningVenueId"] == second_vid and fin["group"]["votingOpen"] is False

        # 6. Deposit Tiers + Guest Reliability + Bill Adjustment
        d_ns = server.load_data()
        d_ns["reservations"].append({"id": "ns-1", "venueId": "v1", "phone": "9990001112", "status": "no_show"})
        server.save_data(d_ns)

        c_dep1, dep1 = req(f"{base}/api/reserve", "POST", {
            "venueId": "v1", "guestName": "Clean Guest", "phone": "9990001111",
            "slotMode": "scheduled", "scheduledDate": tomorrow, "scheduledTime": "14:00", "partySize": 4
        })
        c_dep2, dep2 = req(f"{base}/api/reserve", "POST", {
            "venueId": "v1", "guestName": "NoShow Guest", "phone": "9990001112",
            "slotMode": "scheduled", "scheduledDate": tomorrow, "scheduledTime": "16:00", "partySize": 4
        })
        assert c_dep1 == 200 and c_dep2 == 200
        assert dep2["reservation"]["depositRequiredPaise"] > dep1["reservation"]["depositRequiredPaise"]
        assert "Reliability Guard" in dep2["reservation"]["depositTierLabel"]

        d_paid = server.load_data()
        for r in d_paid["reservations"]:
            if r["id"] == dep1["reservation"]["id"]:
                r["paymentStatus"] = "deposit_paid"
                r["depositPaidPaise"] = dep1["reservation"]["depositRequiredPaise"]
        server.save_data(d_paid)

        c_bill, bill = req(f"{base}/api/order/calculate-bill", "POST", {
            "venueId": "v1", "reservationId": dep1["reservation"]["id"],
            "items": [{"name": "Mountain Cheese Maggi", "qty": 4}]
        })
        assert c_bill == 200 and bill["depositCreditedPaise"] == dep1["reservation"]["depositRequiredPaise"], bill

        print("ALL PHASE 3, PHASE 4, GROUP VOTE & DEPOSIT TIER TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
