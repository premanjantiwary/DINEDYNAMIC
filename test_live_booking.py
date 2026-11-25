import urllib.request
import json

BASE_URL = "http://localhost:5000"

def post(endpoint, data):
    req = urllib.request.Request(
        f"{BASE_URL}{endpoint}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))

def get(endpoint):
    with urllib.request.urlopen(f"{BASE_URL}{endpoint}") as resp:
        return json.loads(resp.read().decode("utf-8"))

print("=== 1. TEST LIVE TABLE RESERVATION (/api/reserve) ===")
venues_data = get("/api/venues?budget=14000")
venue = venues_data["venues"][0]
print(f"Target Venue: {venue['name']} ({venue['id']})")

reserve_resp = post("/api/reserve", {
    "venueId": venue["id"],
    "guestName": "Aarav Sharma",
    "phone": "+91 98765 43210",
    "timeSlot": "Immediate (Next 15 Mins)",
    "seatingPref": "Mountain View Window",
    "partySize": 4,
    "partyType": "Boys Group"
})

print(f"Success: {reserve_resp['success']}")
print(f"Assigned Table: {reserve_resp['tableName']}")
print(f"Check-In OTP: {reserve_resp['checkInOtp']}")
res = reserve_resp["reservation"]
assert reserve_resp["success"] == True
assert "Table T-" in reserve_resp["tableName"]
assert len(reserve_resp["checkInOtp"]) == 4

print("\n=== 2. TEST RESERVATION STATUS CHECK (/api/reservation/status) ===")
status_resp = get(f"/api/reservation/status?id={res['id']}")
assert status_resp["success"] == True
assert status_resp["reservation"]["status"] == "held"
print(f"Live Status: {status_resp['reservation']['status']}")

print("\n=== 3. TEST CAFE FLOOR DESK SYNC (/api/owner/reservations) ===")
owner_res = get("/api/owner/reservations")
assert owner_res["success"] == True
matching = [r for r in owner_res["reservations"] if r["id"] == res["id"]]
assert len(matching) == 1, "Reservation not found in owner floor desk!"
print(f"Floor Desk contains {len(owner_res['reservations'])} total reservations. Found Aarav Sharma!")

print("\n=== 4. TEST 1-CLICK OWNER SEATING (/api/owner/seat-reservation) ===")
seat_resp = post("/api/owner/seat-reservation", {
    "reservationId": res["id"]
})
assert seat_resp["success"] == True
assert seat_resp["reservation"]["status"] == "seated"
print(f"Floor Seat Result: {seat_resp['message']}")

print("\n=== 5. TEST TABLE HOLD CANCELLATION & RELEASE (/api/reservation/cancel) ===")
# Reserve another table to test cancellation
reserve_cancel_test = post("/api/reserve", {
    "venueId": venue["id"],
    "guestName": "Cancel Test User",
    "phone": "+91 99999 88888",
    "timeSlot": "In 30 Minutes",
    "seatingPref": "Outdoor Terrace",
    "partySize": 2,
    "partyType": "Couple"
})
cancel_id = reserve_cancel_test["reservation"]["id"]
cancel_resp = post("/api/reservation/cancel", {
    "reservationId": cancel_id
})
assert cancel_resp["success"] == True
assert cancel_resp["reservation"]["status"] == "cancelled"
print(f"Cancel Result: {cancel_resp['message']}")

print("\n>>> ALL LIVE TABLE BOOKING & FLOOR DESK TESTS PASSED 100%! <<<")
