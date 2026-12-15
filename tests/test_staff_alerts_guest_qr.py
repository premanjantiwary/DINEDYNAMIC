import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import db
import server


def req(url, method="GET", body=None, token=None, ip="10.0.0.1"):
    headers = {"Content-Type": "application/json", "X-Forwarded-For": ip}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_phases_5_6_7():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    orig_pg = db.is_postgres_active
    db.is_postgres_active = lambda: False
    db._MEM_CACHE = None
    orig_data = server.load_data()
    try:
        data = server.load_data()
        venues = data.get("venues", [])
        assert len(venues) >= 2
        v1 = venues[0]["id"]
        v2 = venues[1]["id"]
        dish_name = venues[0]["menu"][0]["name"]

        # Clean test records
        data["staffMembers"] = []
        data["staffAlerts"] = []
        data["walkInSessions"] = []
        data.setdefault("shiftSections", {})[v1] = {}
        data.setdefault("venueStaffSettings", {})[v1] = {
            "busyThreshold": 2,
            "escalateWaiterSec": 1,
            "escalateManagerSec": 2,
            "foodLateMultiplier": 1.0,
        }

        tok_owner1 = server.generate_session_token("t-own-1", "owner")
        tok_user1 = server.generate_session_token("t-usr-1", "user")
        tok_user2 = server.generate_session_token("t-usr-2", "user")
        tok_user3 = server.generate_session_token("t-usr-3", "user")
        data.setdefault("sessions", {})[tok_owner1] = {"userId": "t-own-1", "role": "owner", "linkedVenueId": v1}
        data["sessions"][tok_user1] = {"userId": "t-usr-1", "userName": "User One", "role": "user", "linkedVenueId": None}
        data["sessions"][tok_user2] = {"userId": "t-usr-2", "userName": "User Two", "role": "user", "linkedVenueId": None}
        data["sessions"][tok_user3] = {"userId": "t-usr-3", "userName": "User Three", "role": "user", "linkedVenueId": None}

        # Seed a confirmed booking on T-04 for v1
        res_id = "TEST-QR-BOOK-T04"
        data["reservations"] = [r for r in data.get("reservations", []) if r.get("id") != res_id]
        data["reservations"].append({
            "id": res_id,
            "holdId": res_id,
            "venueId": v1,
            "userId": "t-usr-1",
            "tableId": "T-04",
            "tableName": "T-04",
            "status": "confirmed",
            "scheduledAt": time.time(),
            "createdAt": time.time(),
            "preOrder": [{"name": dish_name, "qty": 2}],
        })
        server.save_data(data)

        # 1. Owner adds Manager, Waiter 1, Waiter 2, Kitchen
        for uname, name, role in [
            ("mgr_v1", "Meera Mgr", "manager"),
            ("w1_v1", "Rohan W1", "waiter"),
            ("w2_v1", "Asha W2", "waiter"),
            ("kit_v1", "Kabir Kit", "kitchen"),
        ]:
            code, res = req(f"{base}/api/owner/staff/add", "POST", {
                "name": name, "role": role, "username": uname, "password": "pass1234"
            }, token=tok_owner1)
            assert code == 200 and res["success"], res

        # Login each staff member
        tokens = {}
        staff_ids = {}
        for uname in ("mgr_v1", "w1_v1", "w2_v1", "kit_v1"):
            code, res = req(f"{base}/api/staff/login", "POST", {"username": uname, "password": "pass1234"})
            assert code == 200 and res["success"], res
            tokens[uname] = res["token"]
            staff_ids[uname] = res["staff"]["id"]

        # Role enforcement: waiter & user cannot add staff (403)
        code, _ = req(f"{base}/api/owner/staff/add", "POST", {
            "name": "Bad", "role": "waiter", "username": "bad_w", "password": "pass1234"
        }, token=tokens["w1_v1"])
        assert code == 403
        code, _ = req(f"{base}/api/staff/dashboard", "GET", token=tok_user1)
        assert code == 403

        # Wrong-cafe isolation: v1 staff cannot access v2 dashboard (403)
        code, _ = req(f"{base}/api/staff/dashboard?venueId={v2}", "GET", token=tokens["w1_v1"])
        assert code == 403

        # 2. Manager assigns T-04 and T-05 to Waiter 1
        code, res = req(f"{base}/api/staff/sections/assign", "POST", {
            "waiterId": staff_ids["w1_v1"], "tableIds": ["T-04", "T-05"]
        }, token=tokens["mgr_v1"])
        assert code == 200 and res["success"]

        # Verify Waiter 1 sees their own tables first
        code, dash = req(f"{base}/api/staff/dashboard", "GET", token=tokens["w1_v1"])
        assert code == 200 and dash["tables"][0]["isMine"] is True

        # 3. Unauthenticated QR scan / request / order is rejected (401 LOGIN_REQUIRED)
        code, unauth = req(f"{base}/api/guest/table-scan?venueId={v1}&tableId=T-04", "GET", ip="10.0.0.2")
        assert code == 401 and unauth.get("requiresAuth") is True
        code, _ = req(f"{base}/api/guest/request", "POST", {"venueId": v1, "tableId": "T-05", "requestType": "call_waiter"}, ip="10.0.0.2")
        assert code == 401
        code, _ = req(f"{base}/api/guest/order", "POST", {"venueId": v1, "tableId": "T-05", "items": [{"name": dish_name, "qty": 1}]}, ip="10.0.0.2")
        assert code == 401

        # Booked logged-in user vs another logged-in user at T-04 (reserved table handling)
        code, scan_booked = req(f"{base}/api/guest/table-scan?venueId={v1}&tableId=T-04&holdId={res_id}", "GET", token=tok_user1)
        assert code == 200 and scan_booked["mode"] == "booked"
        assert scan_booked["tableLabel"] == "Your table T-04"
        assert len(scan_booked["reservation"]["preOrder"]) == 1

        code, scan_conflict = req(f"{base}/api/guest/table-scan?venueId={v1}&tableId=T-04", "GET", token=tok_user2, ip="10.0.0.2")
        assert code == 200 and scan_conflict["mode"] == "reserved"
        assert scan_conflict["message"] == "This table is reserved"

        code, order_conflict = req(f"{base}/api/guest/order", "POST", {
            "venueId": v1, "tableId": "T-04", "items": [{"name": dish_name, "qty": 1}]
        }, token=tok_user2, ip="10.0.0.2")
        assert code == 409 and order_conflict["error"] == "This table is reserved"

        # 4. Logged-in user (tok_user2) on free table T-05; tok_user3 cannot hijack occupied T-05
        code, scan_free = req(f"{base}/api/guest/table-scan?venueId={v1}&tableId=T-05", "GET", token=tok_user2, ip="10.0.0.3")
        assert code == 200 and scan_free["mode"] == "walk_in"

        code, scan_hijack = req(f"{base}/api/guest/table-scan?venueId={v1}&tableId=T-05", "GET", token=tok_user3, ip="10.0.0.8")
        assert code == 200 and scan_hijack["mode"] == "reserved"

        code, req_res = req(f"{base}/api/guest/request", "POST", {
            "venueId": v1, "tableId": "T-05", "requestType": "call_waiter"
        }, token=tok_user2, ip="10.0.0.3")
        assert code == 200 and req_res["request"]["status"] == "Waiter notified"
        alert_id = req_res["request"]["id"]

        # Guest status hides staff names
        code, gst = req(f"{base}/api/guest/status?venueId={v1}&tableId=T-05", "GET", token=tok_user2, ip="10.0.0.3")
        assert code == 200
        assert "Rohan" not in json.dumps(gst) and "Meera" not in json.dumps(gst)

        # 5. Escalation timing (shortened timers: 1s waiter, 2s manager)
        time.sleep(1.15)
        code, dash_esc1 = req(f"{base}/api/staff/dashboard", "GET", token=tokens["mgr_v1"])
        alt1 = next(a for a in dash_esc1["alerts"] if a["id"] == alert_id)
        assert alt1["escalationLevel"] == 1, f"Expected waiter escalation, got {alt1}"
        assert alt1["assignedStaffId"] == staff_ids["w2_v1"]

        time.sleep(1.1)
        code, dash_esc2 = req(f"{base}/api/staff/dashboard", "GET", token=tokens["mgr_v1"])
        alt2 = next(a for a in dash_esc2["alerts"] if a["id"] == alert_id)
        assert alt2["escalationLevel"] == 2 and alt2["assignedRole"] == "manager", alt2

        # 6. Acknowledge stops escalation & updates guest status to "On the way"
        code, ack_res = req(f"{base}/api/staff/alert/ack", "POST", {"alertId": alert_id}, token=tokens["mgr_v1"])
        assert code == 200 and ack_res["alert"]["status"] == "acknowledged"
        assert ack_res["alert"]["acknowledgedByName"] == "Meera Mgr"

        # New alert acknowledged immediately must NOT escalate even after waiting past escalateManagerSec
        code, req2 = req(f"{base}/api/guest/request", "POST", {
            "venueId": v1, "tableId": "T-05", "requestType": "bill_request"
        }, token=tok_user2, ip="10.0.0.4")
        assert code == 200
        ack_stop_id = req2["request"]["id"]
        code, _ = req(f"{base}/api/staff/alert/ack", "POST", {"alertId": ack_stop_id}, token=tokens["w1_v1"])
        assert code == 200
        time.sleep(2.2)
        code, dash_after_ack = req(f"{base}/api/staff/dashboard", "GET", token=tokens["mgr_v1"])
        stopped_alt = next(a for a in dash_after_ack["alerts"] if a["id"] == ack_stop_id)
        assert stopped_alt["status"] == "acknowledged" and stopped_alt["escalationLevel"] == 0

        code, gst2 = req(f"{base}/api/guest/status?venueId={v1}&tableId=T-05", "GET", token=tok_user2, ip="10.0.0.3")
        assert any(r["id"] == alert_id and r["status"] == "On the way" for r in gst2["requests"])
        assert "Meera" not in json.dumps(gst2)

        # 7. Auto-Busy threshold (2 open alerts -> Waiter 1 becomes Busy; new alert goes to Waiter 2)
        for i in range(2):
            c, r = req(f"{base}/api/guest/request", "POST", {
                "venueId": v1, "tableId": "T-05", "requestType": "call_waiter"
            }, token=tok_user2, ip=f"10.0.1.{i}")
            assert c == 200
        code, dash_busy = req(f"{base}/api/staff/dashboard", "GET", token=tokens["w1_v1"])
        assert dash_busy["me"]["status"] == "busy" and dash_busy["me"]["autoBusy"] is True

        # 8. Rate limit stops spam alerts (limit=3 per 60s)
        for i in range(3):
            c, _ = req(f"{base}/api/guest/request", "POST", {
                "venueId": v1, "tableId": "T-05", "requestType": "bill_request"
            }, token=tok_user2, ip="10.0.9.9")
            assert c == 200
        c_spam, _ = req(f"{base}/api/guest/request", "POST", {
            "venueId": v1, "tableId": "T-05", "requestType": "bill_request"
        }, token=tok_user2, ip="10.0.9.9")
        assert c_spam == 429

        # 9. Rate limit stops spam orders (limit=3 per 60s)
        for i in range(3):
            c, _ = req(f"{base}/api/guest/order", "POST", {
                "venueId": v1, "tableId": "T-05", "items": [{"name": dish_name, "qty": 1}]
            }, token=tok_user2, ip="10.0.9.10")
            assert c == 200
        c_ord_spam, _ = req(f"{base}/api/guest/order", "POST", {
            "venueId": v1, "tableId": "T-05", "items": [{"name": dish_name, "qty": 1}]
        }, token=tok_user2, ip="10.0.9.10")
        assert c_ord_spam == 429
    finally:
        server.save_data(orig_data)
        db.is_postgres_active = orig_pg
        db._MEM_CACHE = None
        httpd.shutdown()
