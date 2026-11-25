"""
=============================================================================
DINEDYNAMIC AUTOMATED TEST SUITE: PRE-ORDER, LOCATION & KITCHEN HEAD-START
Verifies:
  1. Dehradun Locality Hubs API (/api/locations)
  2. Haversine Locality Distance Sorting (/api/venues?locality=...)
  3. Pre-Order Itemized Bill Engine (/api/order/calculate-bill)
  4. Advance Commitment Deposit Splits (25%, 50%) & Platform Fee
  5. Kitchen Head-Start Lifecycle:
     Deposit Paid -> Pending Arrival -> Trigger 15m Cooking -> Kitchen Ready -> Check-In OTP
=============================================================================
"""

import urllib.request
import json
import time

BASE_URL = "http://localhost:5000"

def post_json(endpoint, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"{BASE_URL}{endpoint}", data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read().decode("utf-8"))

def get_json(endpoint):
    with urllib.request.urlopen(f"{BASE_URL}{endpoint}") as res:
        return json.loads(res.read().decode("utf-8"))

def run_tests():
    print("===================================================================")
    print("🚀 STARTING PRE-ORDER, LOCATION & KITCHEN HEAD-START TEST SUITE")
    print("===================================================================")

    # -------------------------------------------------------------------------
    # TEST 1: Dehradun Locality Hubs API
    # -------------------------------------------------------------------------
    print("\n[TEST 1] Verifying /api/locations endpoint...")
    loc_res = get_json("/api/locations")
    assert loc_res.get("success") is True, "Failed to fetch locations"
    locations = loc_res.get("locations", [])
    assert len(locations) >= 6, f"Expected at least 6 hubs, got {len(locations)}"
    hub_ids = [l["id"] for l in locations]
    assert "rajpur_road" in hub_ids, "Missing rajpur_road hub"
    assert "clock_tower" in hub_ids, "Missing clock_tower hub"
    assert "clement_town" in hub_ids, "Missing clement_town hub"
    print(f"  ✓ Found {len(locations)} verified Dehradun localities: {', '.join(hub_ids[:4])}...")

    # -------------------------------------------------------------------------
    # TEST 2: Locality-based Dynamic Haversine Distances
    # -------------------------------------------------------------------------
    print("\n[TEST 2] Verifying locality distance recalculations...")
    venues_rajpur = get_json("/api/venues?locality=rajpur_road&budget=30000")
    assert venues_rajpur.get("success") is True
    venues_list = venues_rajpur.get("venues", [])
    assert len(venues_list) > 0, "No venues returned for rajpur_road"
    first_venue = venues_list[0]
    assert "distanceKm" in first_venue, "distanceKm missing in venue"
    rajpur_dist = first_venue["distanceKm"]

    venues_clement = get_json("/api/venues?locality=clement_town&budget=30000")
    clement_dist = next((v["distanceKm"] for v in venues_clement["venues"] if v["id"] == first_venue["id"]), None)
    assert clement_dist is not None
    assert rajpur_dist != clement_dist, "Distances should differ between Rajpur Road and Clement Town"
    print(f"  ✓ Distance to {first_venue['name']}: {rajpur_dist} km from Rajpur Rd vs {clement_dist} km from Clement Town")

    # -------------------------------------------------------------------------
    # TEST 3: Pre-Order Itemized Bill Calculation
    # -------------------------------------------------------------------------
    print("\n[TEST 3] Verifying /api/order/calculate-bill with 25% deposit...")
    target_venue_id = first_venue["id"]
    test_items = [
        {"name": "Mountain Cheese Maggi", "pricePaise": 8000, "qty": 2, "notes": "Extra spicy"},
        {"name": "Kulhad Masala Chai", "pricePaise": 4000, "qty": 2, "notes": "Less sugar"}
    ]
    # Subtotal = 2*80 + 2*40 = 24000 paise (₹240)
    bill_calc = post_json("/api/order/calculate-bill", {
        "venueId": target_venue_id,
        "items": test_items,
        "partySize": 4,
        "depositPercent": 25
    })
    assert bill_calc.get("success") is True, f"Calculate bill failed: {bill_calc}"
    assert bill_calc["itemSubtotalPaise"] == 24000, f"Expected 24000 paise subtotal, got {bill_calc['itemSubtotalPaise']}"
    assert bill_calc["platformFeePaise"] == 2000, "Expected ₹20 platform convenience fee"
    expected_final = 24000 - bill_calc["discountPaise"] + 2000
    assert bill_calc["finalTotalPaise"] == expected_final
    expected_deposit = (expected_final * 25) // 100
    assert bill_calc["depositPaise"] == expected_deposit, f"Deposit mismatch: expected {expected_deposit}, got {bill_calc['depositPaise']}"
    assert bill_calc["balancePaise"] == (expected_final - expected_deposit)
    assert bill_calc["perPersonPaise"] == expected_final // 4
    print(f"  ✓ Bill Subtotal: ₹{bill_calc['itemSubtotalPaise']/100} | Fee: ₹{bill_calc['platformFeePaise']/100} | Final: ₹{bill_calc['finalTotalPaise']/100}")
    print(f"  ✓ 25% Deposit Payable Now: ₹{bill_calc['depositPaise']/100} | Balance at Cafe: ₹{bill_calc['balancePaise']/100} | Per Person: ₹{bill_calc['perPersonPaise']/100}")

    # -------------------------------------------------------------------------
    # TEST 4: Pre-Order Bill with 50% Priority Fast-Track Deposit
    # -------------------------------------------------------------------------
    print("\n[TEST 4] Verifying /api/order/calculate-bill with 50% deposit...")
    bill_calc_50 = post_json("/api/order/calculate-bill", {
        "venueId": target_venue_id,
        "items": test_items,
        "partySize": 2,
        "depositPercent": 50
    })
    assert bill_calc_50.get("success") is True
    assert bill_calc_50["depositPercent"] == 50
    assert bill_calc_50["depositPaise"] == (bill_calc_50["finalTotalPaise"] * 50) // 100
    print(f"  ✓ 50% Deposit: ₹{bill_calc_50['depositPaise']/100} | Balance: ₹{bill_calc_50['balancePaise']/100}")

    # -------------------------------------------------------------------------
    # TEST 5: Lock Table & Pay Advance Deposit with UPI
    # -------------------------------------------------------------------------
    print("\n[TEST 5] Submitting Pre-Order deposit payment (/api/payment/verify)...")
    order_id = f"ORDER-TEST-{int(time.time())}"
    pay_res = post_json("/api/payment/verify", {
        "orderId": order_id,
        "venueId": target_venue_id,
        "payablePaise": bill_calc["depositPaise"],
        "depositPaise": bill_calc["depositPaise"],
        "balancePaise": bill_calc["balancePaise"],
        "finalTotalPaise": bill_calc["finalTotalPaise"],
        "depositPercent": 25,
        "isKitchenPrep": True,
        "items": bill_calc["items"],
        "paymentMethod": "upi_gpay",
        "guestName": "Aryan Gupta",
        "partySize": 4,
        "partyType": "Group"
    })
    assert pay_res.get("success") is True, f"Payment verify failed: {pay_res}"
    check_in_otp = pay_res.get("checkInOtp")
    assert check_in_otp and len(check_in_otp) == 4, f"Invalid OTP: {check_in_otp}"
    print(f"  ✓ Pre-order confirmed! Order ID: {order_id} | Check-in OTP: {check_in_otp}")
    print(f"  ✓ Status: {pay_res['status']} | Prep Status: {pay_res['paymentRecord'].get('prepStatus')}")

    # -------------------------------------------------------------------------
    # TEST 6: Kitchen Head-Start Trigger: "I'm 10-15 Mins Away"
    # -------------------------------------------------------------------------
    print("\n[TEST 6] Triggering Kitchen Head-Start: 'I am 10-15 mins away' (/api/order/trigger-prep)...")
    prep_res = post_json("/api/order/trigger-prep", {
        "holdId": order_id,
        "etaMinutes": 15
    })
    assert prep_res.get("success") is True, f"Trigger prep failed: {prep_res}"
    res_obj = prep_res.get("reservation", {})
    assert res_obj.get("prepStatus") == "cooking", f"Expected prepStatus 'cooking', got {res_obj.get('prepStatus')}"
    assert res_obj.get("etaMinutes") == 15, "Expected etaMinutes 15"
    assert "prepStartedAt" in res_obj, "prepStartedAt timestamp missing"
    print(f"  ✓ Kitchen alerted! Status: {res_obj['prepStatus']} | ETA: {res_obj['etaMinutes']}m | Table: {res_obj.get('tableName')}")

    # -------------------------------------------------------------------------
    # TEST 7: Cafe Floor Desk Observes Order in Kitchen Monitor
    # -------------------------------------------------------------------------
    print("\n[TEST 7] Verifying Cafe Floor Desk sync (/api/owner/reservations)...")
    owner_res = get_json("/api/owner/reservations")
    assert owner_res.get("success") is True
    matched_owner_order = next((r for r in owner_res["reservations"] if r.get("holdId") == order_id), None)
    assert matched_owner_order is not None, "Order not found in cafe owner reservations"
    assert matched_owner_order["prepStatus"] == "cooking"
    assert len(matched_owner_order.get("orderItems", [])) == 2
    print(f"  ✓ Cafe Floor Desk has live order with {len(matched_owner_order['orderItems'])} dishes! Cooking timer active.")

    # -------------------------------------------------------------------------
    # TEST 8: Cafe Chef Marks Order as Plated & Ready
    # -------------------------------------------------------------------------
    print("\n[TEST 8] Chef marks food as ready (/api/owner/kitchen-ready)...")
    ready_res = post_json("/api/owner/kitchen-ready", {
        "reservationId": matched_owner_order["id"]
    })
    assert ready_res.get("success") is True, f"Kitchen ready failed: {ready_res}"
    assert ready_res["reservation"]["prepStatus"] == "ready"
    print(f"  ✓ Food marked as plated and ready for {ready_res['reservation'].get('tableName')}!")

    # -------------------------------------------------------------------------
    # TEST 9: Diner Check-In with OTP at Cafe Counter
    # -------------------------------------------------------------------------
    print("\n[TEST 9] Diner arrives at cafe and verifies OTP (/api/owner/verify-checkin)...")
    checkin_res = post_json("/api/owner/verify-checkin", {
        "otp": check_in_otp
    })
    assert checkin_res.get("success") is True, f"Check-in verification failed: {checkin_res}"
    assert checkin_res["reservation"]["status"] == "seated"
    print(f"  ✓ OTP {check_in_otp} verified! Guest marked as Seated.")

    print("\n===================================================================")
    print("🎉 ALL 9 AUTOMATED TESTS PASSED WITH 100% SUCCESS!")
    print("===================================================================")

if __name__ == "__main__":
    run_tests()
