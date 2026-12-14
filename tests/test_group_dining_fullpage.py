import os
import sys
import time
import urllib.request
import urllib.error
import json
import threading
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402


def _req(base_url, path, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_group_dining_fullpage_lifecycle():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. Unauthenticated create/status rejected
        st, _ = _req(base, "/api/group/create", "POST", {"groupName": "Test"})
        assert st == 401

        # Create 3 authenticated users via register-password
        users = []
        ts = int(time.time() * 1000)
        for idx, uname in enumerate(["Alice Host", "Bob Friend", "Cara Friend"]):
            email = f"grp_test_{ts}_{idx}@example.com"
            st, reg = _req(base, "/api/auth/register-password", "POST", {
                "name": uname, "email": email, "password": "Password123!"
            })
            assert st == 200 and reg["success"], reg
            users.append(reg["token"])

        host_tok, bob_tok, cara_tok = users

        # 2. Host creates group with 3 cafes
        st, vdata = _req(base, "/api/venues?budget=100000", "GET")
        v_ids = [v["id"] for v in vdata["venues"][:3]]
        st, created = _req(base, "/api/group/create", "POST", {
            "groupName": "Weekend Chai",
            "date": "2026-12-20",
            "time": "19:30",
            "budgetPerPersonPaise": 25000,
            "guestLimit": 5,
            "venueIds": v_ids
        }, token=host_tok)
        assert st == 200 and created["success"]
        grp = created["group"]
        gid = grp["groupId"]
        inv = grp["inviteToken"]

        # 3. Non-member cannot view group status or chat (403)
        st, _ = _req(base, f"/api/group/status?groupId={gid}", "GET", token=bob_tok)
        assert st == 403
        st, _ = _req(base, f"/api/group/chat?groupId={gid}", "GET", token=bob_tok)
        assert st == 403

        # Safe invite preview works without exposing chat/members
        st, prev = _req(base, f"/api/group/invite-preview?groupId={gid}&inviteToken={inv}", "GET")
        assert st == 200 and prev["preview"]["groupName"] == "Weekend Chai"
        assert "messages" not in prev["preview"]

        # 4. Bob and Cara join after login
        st, j1 = _req(base, "/api/group/join", "POST", {"groupId": gid, "inviteToken": inv}, token=bob_tok)
        assert st == 200 and j1["success"]
        st, j2 = _req(base, "/api/group/join", "POST", {"groupId": gid, "inviteToken": inv}, token=cara_tok)
        assert st == 200 and j2["success"]

        # 5. Chat saved on server
        st, cpost = _req(base, "/api/group/chat", "POST", {"groupId": gid, "text": "Hey everyone!"}, token=bob_tok)
        assert st == 200 and cpost["message"]["senderName"] == "Bob Friend"
        st, cget = _req(base, f"/api/group/chat?groupId={gid}", "GET", token=cara_tok)
        assert st == 200 and any(m["text"] == "Hey everyone!" for m in cget["messages"])

        # 6. Voting & tie-break
        st, _ = _req(base, "/api/group/vote", "POST", {"groupId": gid, "venueId": v_ids[1]}, token=bob_tok)
        assert st == 200
        st, _ = _req(base, "/api/group/vote", "POST", {"groupId": gid, "venueId": v_ids[1]}, token=cara_tok)
        assert st == 200
        # Change Cara's vote to v_ids[0] -> tie (1 vs 1? Host voted v_ids[0] initially -> 2 vs 1, wait: vote v_ids[2] for Cara -> 1,1,1 tie!)
        st, _ = _req(base, "/api/group/vote", "POST", {"groupId": gid, "venueId": v_ids[2]}, token=cara_tok)
        assert st == 200
        st, tie_res = _req(base, "/api/group/finalize-vote", "POST", {"groupId": gid}, token=host_tok)
        assert st == 409 and tie_res["error"] == "TIE_BREAK_REQUIRED"
        st, fin = _req(base, "/api/group/finalize-vote", "POST", {"groupId": gid, "winnerVenueId": v_ids[1]}, token=host_tok)
        assert st == 200 and fin["winningVenueId"] == v_ids[1]
        assert fin["group"]["pinnedVenue"]["venueId"] == v_ids[1]

        # 7. Exact-total equal split (1000 paise across 3 -> 334 + 333 + 333 = 1000)
        st, sp = _req(base, "/api/group/split/create", "POST", {
            "groupId": gid, "mode": "equal", "totalPaise": 1000
        }, token=host_tok)
        assert st == 200
        shares = sp["split"]["shares"]
        assert sum(s["sharePaise"] for s in shares) == 1000

        # Bob gets notification
        st, notifs = _req(base, "/api/group/notifications", "GET", token=bob_tok)
        assert st == 200 and len(notifs["notifications"]) >= 1

        # Pay all shares -> sets 24h closeAt
        for tok, sh in zip(users, shares):
            st, pay = _req(base, "/api/group/split/verify-payment", "POST", {
                "groupId": gid, "participantId": sh["participantId"], "paymentMethod": "upi_gpay"
            }, token=tok)
            assert st == 200 and pay["receipt"]["payablePaise"] == sh["sharePaise"]

        st, st_after = _req(base, f"/api/group/status?groupId={gid}", "GET", token=host_tok)
        assert st_after["group"]["split"]["unpaidPaise"] == 0
        assert st_after["group"]["closeAt"] is not None

        # Owner Keep group clears closeAt
        st, kept = _req(base, "/api/group/keep", "POST", {"groupId": gid}, token=host_tok)
        assert st == 200 and kept["group"]["keepGroup"] is True and kept["group"]["closeAt"] is None

        # Owner removes Cara
        cara_pid = j2["participantId"]
        st, rem = _req(base, "/api/group/remove-member", "POST", {"groupId": gid, "participantId": cara_pid}, token=host_tok)
        assert st == 200
        st, _ = _req(base, f"/api/group/status?groupId={gid}", "GET", token=cara_tok)
        assert st == 403
    finally:
        httpd.shutdown()
