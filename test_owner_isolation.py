import json
import threading
import time
import urllib.request
import urllib.error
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
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def run_tests():
    # Start server on an ephemeral port
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    # Prepare isolated test state in data_store
    orig_data = server.load_data()
    try:
        data = server.load_data()
        venues = data.get("venues", [])
        assert len(venues) >= 2, "Need at least 2 venues in data_store"
        v1 = venues[0]["id"]
        v2 = venues[1]["id"]

        tok_owner1 = server.generate_session_token("test-owner-1", "owner")
        tok_owner2 = server.generate_session_token("test-owner-2", "owner")
        tok_user = server.generate_session_token("test-diner-1", "user")
        tok_dev = server.generate_session_token("test-dev-1", "dev")

        data.setdefault("sessions", {})
        data["sessions"][tok_owner1] = {"userId": "test-owner-1", "role": "owner", "linkedVenueId": v1}
        data["sessions"][tok_owner2] = {"userId": "test-owner-2", "role": "owner", "linkedVenueId": v2}
        data["sessions"][tok_user] = {"userId": "test-diner-1", "role": "user", "linkedVenueId": None}
        data["sessions"][tok_dev] = {"userId": "test-dev-1", "role": "dev", "linkedVenueId": None}

        res1_id = "TEST-RES-V1"
        res2_id = "TEST-RES-V2"
        data["reservations"] = [r for r in data.get("reservations", []) if r.get("id") not in (res1_id, res2_id)]
        data["reservations"].extend([
            {
                "id": res1_id, "holdId": res1_id, "venueId": v1, "venueName": venues[0]["name"],
                "guestName": "Guest One", "tableName": "T1", "status": "confirmed",
                "checkInOtp": "1111", "createdAt": time.time(), "prepStatus": "requested"
            },
            {
                "id": res2_id, "holdId": res2_id, "venueId": v2, "venueName": venues[1]["name"],
                "guestName": "Guest Two", "tableName": "T2", "status": "confirmed",
                "checkInOtp": "2222", "createdAt": time.time(), "prepStatus": "requested"
            }
        ])
        server.save_data(data)

        # 1. Unauthenticated blocked
        code, resp = make_req(f"{base}/api/owner/reservations")
        assert code == 403, f"Expected 403 for unauth, got {code}: {resp}"

        # 2. Diner blocked
        code, resp = make_req(f"{base}/api/owner/reservations", token=tok_user)
        assert code == 403, f"Expected 403 for diner, got {code}: {resp}"

        # 3. Owner 1 sees ONLY v1
        code, resp = make_req(f"{base}/api/owner/reservations", token=tok_owner1)
        assert code == 200 and resp.get("success")
        ids1 = {r["id"] for r in resp["reservations"]}
        assert res1_id in ids1 and res2_id not in ids1, f"Owner 1 saw wrong reservations: {ids1}"
        assert all(r["venueId"] == v1 for r in resp["reservations"])

        # 4. Owner 2 sees ONLY v2
        code, resp = make_req(f"{base}/api/owner/reservations", token=tok_owner2)
        assert code == 200 and resp.get("success")
        ids2 = {r["id"] for r in resp["reservations"]}
        assert res2_id in ids2 and res1_id not in ids2, f"Owner 2 saw wrong reservations: {ids2}"
        assert all(r["venueId"] == v2 for r in resp["reservations"])

        # 5. Cross-venue mutations blocked (Owner 1 acting on v2's reservation)
        for endpoint, payload in [
            ("/api/owner/seat-reservation", {"reservationId": res2_id}),
            ("/api/owner/start-cooking", {"reservationId": res2_id}),
            ("/api/owner/kitchen-ready", {"reservationId": res2_id}),
            ("/api/owner/verify-checkin", {"otp": "2222"}),
        ]:
            code, resp = make_req(f"{base}{endpoint}", method="POST", body=payload, token=tok_owner1)
            assert code == 403, f"Expected 403 for cross-venue {endpoint}, got {code}: {resp}"

        # 6. Unauthenticated mutations blocked
        for endpoint, payload in [
            ("/api/owner/seat-reservation", {"reservationId": res1_id}),
            ("/api/owner/start-cooking", {"reservationId": res1_id}),
            ("/api/owner/kitchen-ready", {"reservationId": res1_id}),
            ("/api/owner/verify-checkin", {"otp": "1111"}),
        ]:
            code, resp = make_req(f"{base}{endpoint}", method="POST", body=payload)
            assert code == 403, f"Expected 403 for unauth {endpoint}, got {code}: {resp}"

        # 7. Own-venue mutations succeed
        code, resp = make_req(f"{base}/api/owner/start-cooking", method="POST", body={"reservationId": res1_id}, token=tok_owner1)
        assert code == 200 and resp.get("success"), f"Owner 1 start-cooking failed: {code} {resp}"

        code, resp = make_req(f"{base}/api/owner/kitchen-ready", method="POST", body={"reservationId": res1_id}, token=tok_owner1)
        assert code == 200 and resp.get("success"), f"Owner 1 kitchen-ready failed: {code} {resp}"

        code, resp = make_req(f"{base}/api/owner/verify-checkin", method="POST", body={"otp": "1111"}, token=tok_owner1)
        assert code == 200 and resp.get("success"), f"Owner 1 verify-checkin failed: {code} {resp}"

        # 8. Dev sees both
        code, resp = make_req(f"{base}/api/owner/reservations", token=tok_dev)
        assert code == 200 and resp.get("success")
        ids_dev = {r["id"] for r in resp["reservations"]}
        assert res1_id in ids_dev and res2_id in ids_dev

        print("ALL OWNER ISOLATION TESTS PASSED!")
    finally:
        server.save_data(orig_data)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
