import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
import server

BASE = ""


def req(path, method="GET", body=None, headers=None):
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def main():
    global BASE
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    BASE = f"http://127.0.0.1:{port}"

    orig = server.load_data()
    try:
        data = server.load_data()
        data["venues"] = json.loads(json.dumps(server.INITIAL_VENUES))
        data["reservations"] = []
        data["celebrations"] = []
        tok_dev = server.generate_session_token("cel-dev", "dev")
        data["sessions"][tok_dev] = {"userId": "cel-dev", "role": "dev"}
        server.save_data(data)
        owner_hdrs = {"Authorization": f"Bearer {tok_dev}"}

        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        day_after = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")

        print("1. Verify 10 Occasion Categories & Venue Config...")
        st, occ = req("/api/celebrations/occasions")
        assert st == 200 and len(occ["occasions"]) == 10

        print("2. Verify access permissions on owner celebration endpoints (403)...")
        st, _ = req("/api/owner/celebrations")
        assert st in (401, 403)

        print("3. Birthday Booking (Special Table) + Decoration + Cake + Surprise Mode...")
        st, b1 = req("/api/celebrations/request", "POST", {
            "venueId": "v1",
            "occasion": "Birthday Celebration",
            "bookingType": "special_table",
            "eventDate": tomorrow,
            "startTime": "19:00",
            "durationHours": 3,
            "guestCount": 4,
            "organiserName": "Aarav",
            "organiserPhone": "9876543210",
            "decorationIds": ["dec-birthday"],
            "cakeIds": ["cake-choc"],
            "flowerIds": ["flw-roses"],
            "serviceIds": ["srv-msg"],
            "foodPackageId": "pkg-veg",
            "isSurprise": True,
            "surpriseDetails": {
                "recipientArrivalTime": "19:30",
                "decorReadyTime": "18:45",
                "staffInstructions": "Hide cake until 8 PM",
                "personalMessage": "Happy 25th!"
            }
        })
        assert st == 200 and b1["success"], f"Birthday request failed: {b1}"
        cel1 = b1["celebration"]
        org_tok1 = b1["organiserToken"]
        assert cel1["totalPaise"] > 0 and cel1["isSurprise"] is True

        print("4. Verify Surprise Mode privacy (public stripped vs organiser visible)...")
        st, pub = req(f"/api/celebrations/status?id={cel1['id']}")
        assert st == 200 and pub["celebration"]["surpriseDetails"].get("hidden") is True
        st, org = req(f"/api/celebrations/status?id={cel1['id']}&organiserToken={org_tok1}")
        assert st == 200 and org["celebration"]["surpriseDetails"]["staffInstructions"] == "Hide cake until 8 PM"

        print("5. Group Invitations, RSVP & Food-Only Split (Deposit NOT auto-split)...")
        st, inv = req("/api/celebrations/invite", "POST", {
            "celebrationId": cel1["id"],
            "organiserToken": org_tok1,
            "guests": [{"name": "Riya", "phone": "9111111111"}],
            "splitFoodExpenses": True
        })
        assert st == 200 and inv["expenseSplit"]["perGuestFoodPaise"] > 0
        assert inv["expenseSplit"]["perGuestDepositPaise"] == 0
        assert inv["publicInvite"]["surpriseDetails"].get("hidden") is True
        gst_id = inv["guests"][0]["id"]
        st, rsvp = req("/api/celebrations/rsvp", "POST", {"celebrationId": cel1["id"], "guestId": gst_id, "rsvp": "attending"})
        assert st == 200 and rsvp["guest"]["rsvp"] == "attending"

        print("6. Private Section Booking & Concurrent Overlap Conflict (409)...")
        st, sec1 = req("/api/celebrations/request", "POST", {
            "venueId": "v1",
            "occasion": "Anniversary",
            "bookingType": "private_section",
            "sectionId": "sec-rooftop",
            "eventDate": tomorrow,
            "startTime": "20:00",
            "durationHours": 3,
            "guestCount": 10,
            "organiserName": "Meera",
            "organiserPhone": "9876500000"
        })
        assert st == 200 and sec1["celebration"]["status"] == "awaiting_approval"

        st, sec_dup = req("/api/celebrations/request", "POST", {
            "venueId": "v1",
            "occasion": "Friends Party",
            "bookingType": "private_section",
            "sectionId": "sec-rooftop",
            "eventDate": tomorrow,
            "startTime": "21:00",
            "durationHours": 2,
            "guestCount": 8,
            "organiserName": "Kabir",
            "organiserPhone": "9876511111"
        })
        assert st == 409 and "SECTION_UNAVAILABLE" in sec_dup["error"]

        print("7. Entire Venue Request, Capacity Validation & Custom Quotation Flow...")
        st, over_cap = req("/api/celebrations/request", "POST", {
            "venueId": "v2",
            "occasion": "Corporate Gathering",
            "bookingType": "entire_venue",
            "eventDate": day_after,
            "startTime": "18:00",
            "durationHours": 4,
            "guestCount": 999,
            "organiserName": "Corp",
            "organiserPhone": "9800000000"
        })
        assert st == 400 and "CAPACITY_EXCEEDED" in over_cap["error"]

        st, ev = req("/api/celebrations/request", "POST", {
            "venueId": "v2",
            "occasion": "Corporate Gathering",
            "bookingType": "entire_venue",
            "eventDate": day_after,
            "startTime": "18:00",
            "durationHours": 4,
            "guestCount": 20,
            "organiserName": "Corp Lead",
            "organiserPhone": "9800000001"
        })
        assert st == 200 and ev["celebration"]["status"] == "awaiting_approval"
        ev_id = ev["celebration"]["id"]

        st, q_res = req("/api/owner/celebrations/quote", "POST", {
            "celebrationId": ev_id,
            "venueChargesPaise": 500000,
            "foodPackagePaise": 1200000,
            "decorationChargesPaise": 200000,
            "cakeChargesPaise": 100000,
            "additionalServicesPaise": 0,
            "advanceRequiredPaise": 600000
        }, owner_hdrs)
        assert st == 200 and q_res["celebration"]["status"] == "awaiting_customer_confirmation"

        st, q_acc = req("/api/celebrations/quote-response", "POST", {"celebrationId": ev_id, "action": "accept"})
        assert st == 200 and q_acc["celebration"]["status"] == "awaiting_advance_payment"

        print("8. Advance Payment, Failed Payment Rejection & Preparation Lifecycle...")
        st, fail_pay = req("/api/celebrations/pay-advance", "POST", {
            "celebrationId": ev_id,
            "paymentMode": "advance",
            "gatewayVerified": False
        })
        assert st == 400 and "PAYMENT_FAILED" in fail_pay["error"]

        st, ok_pay = req("/api/celebrations/pay-advance", "POST", {
            "celebrationId": ev_id,
            "paymentMode": "advance",
            "gatewayVerified": True,
            "gatewayPaymentId": "rzp_test_cel_1"
        })
        assert st == 200 and ok_pay["celebration"]["status"] == "confirmed"
        assert ok_pay["celebration"]["paidPaise"] == 600000

        # Invalid transition check: confirmed -> event_completed directly should fail
        st, bad_tr = req("/api/owner/celebrations/decision", "POST", {"celebrationId": ev_id, "decision": "complete"}, owner_hdrs)
        assert st == 400 and "INVALID_STATUS_TRANSITION" in bad_tr["error"]

        for step in ("start_prep", "setup_ready", "complete"):
            st, tr = req("/api/owner/celebrations/decision", "POST", {"celebrationId": ev_id, "decision": step}, owner_hdrs)
            assert st == 200

        print("9. Cancellation & Refund Workflow...")
        st, pay_b1 = req("/api/celebrations/pay-advance", "POST", {
            "celebrationId": cel1["id"],
            "paymentMode": "advance",
            "gatewayVerified": True,
            "gatewayPaymentId": "rzp_test_cel_2"
        })
        assert st == 200 and pay_b1["celebration"]["status"] == "confirmed"

        st, can_b1 = req("/api/celebrations/cancel", "POST", {"celebrationId": cel1["id"], "reason": "Date changed"})
        assert st == 200 and can_b1["celebration"]["status"] == "refund_pending"

        st, ref_b1 = req("/api/celebrations/refund", "POST", {"celebrationId": cel1["id"]}, owner_hdrs)
        assert st == 200 and ref_b1["celebration"]["status"] == "refunded"

        print("10. Smart Celebration Discovery, Filtering, Sorting & No-Results...")
        # Configure v1 to disable celebrations and verify v1 is excluded from discovery
        st, _ = req("/api/owner/celebrations/config", "POST", {"venueId": "v1", "enabled": False}, owner_hdrs)
        assert st == 200
        st, disc = req("/api/celebrations/discover", "POST", {
            "occasion": "Birthday Celebration",
            "bookingType": "special_table",
            "eventDate": tomorrow,
            "startTime": "19:00",
            "durationHours": 3,
            "guestCount": 4,
            "decorationIds": ["dec-birthday"],
            "cakeIds": ["cake-choc"],
            "sortBy": "highest_rated"
        })
        assert st == 200 and all(r["id"] != "v1" for r in disc["restaurants"]), "Disabled venue must be excluded"
        assert disc["count"] >= 1

        # Re-enable v1, test no-results for impossible guest count (500)
        req("/api/owner/celebrations/config", "POST", {"venueId": "v1", "enabled": True}, owner_hdrs)
        st, none_res = req("/api/celebrations/discover", "POST", {
            "occasion": "Anniversary",
            "bookingType": "entire_venue",
            "eventDate": tomorrow,
            "startTime": "19:00",
            "durationHours": 3,
            "guestCount": 500
        })
        assert st == 200 and none_res["count"] == 0
        assert len(none_res["blockingReasons"]) >= 1
        assert len(none_res["alternatives"]["alternativeTimes"]) >= 1

        print("ALL CELEBRATION, OCCASIONS, SURPRISE MODE & PRIVATE VENUE TESTS PASSED!")
    finally:
        server.save_data(orig)
        httpd.shutdown()


if __name__ == "__main__":
    main()
