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

print("=== 1. VERIFY VENUES EXPOSE CAFE-FUNDED DISCOUNT CONFIG ===")
venues_data = get("/api/venues?budget=14000")
venue = venues_data["venues"][0]
print(f"Checking venue: {venue['name']}")
assert "discountConfig" in venue, "discountConfig missing from venue"
cfg = venue["discountConfig"]
print(f"Discount Config: {cfg['discountPercent']}% OFF (Enabled: {cfg['enabled']})")
assert cfg["enabled"] == True

print("\n=== 2. TEST ZERO-LOSS ORDER CREATION (/api/payment/create-order) ===")
# Example: Table Bill = ₹1,000 (100,000 paise), 4 People Boys Group
bill_paise = 100000
order_resp = post("/api/payment/create-order", {
    "venueId": venue["id"],
    "billPaise": bill_paise,
    "partySize": 4,
    "partyType": "Boys Group"
})

print(f"Order ID: {order_resp['orderId']}")
print(f"Original Table Bill: ₹{order_resp['billPaise'] // 100}")
print(f"Cafe-Funded Discount ({order_resp['discountPercent']}%): -₹{order_resp['discountPaise'] // 100}")
print(f"DineDynamic Platform Fee: +₹{order_resp['platformFeePaise'] // 100}")
print(f"Customer Final Payable: ₹{order_resp['payablePaise'] // 100}")
print(f"Customer Net Savings: ₹{order_resp['netSavingsPaise'] // 100}")
print(f"Platform Net Profit: +₹{order_resp['platformFeePaise'] // 100} (ZERO LOSS!)")

# Arithmetic invariant assertions
assert order_resp["discountPaise"] == (bill_paise * order_resp["discountPercent"]) // 100, "Incorrect discount arithmetic"
assert order_resp["platformFeePaise"] == 2000, "Expected ₹20 platform fee"
assert order_resp["payablePaise"] == bill_paise - order_resp["discountPaise"] + order_resp["platformFeePaise"], "Payable sum mismatch"
assert order_resp["cafePayoutPaise"] == bill_paise - order_resp["discountPaise"], "Cafe payout mismatch"

print("\n=== 3. TEST PAYMENT VERIFICATION (/api/payment/verify) ===")
verify_resp = post("/api/payment/verify", {
    "orderId": order_resp["orderId"],
    "venueId": venue["id"],
    "payablePaise": order_resp["payablePaise"],
    "discountPaise": order_resp["discountPaise"],
    "platformFeePaise": order_resp["platformFeePaise"],
    "paymentMethod": "upi_gpay",
    "guestName": "Boys Group Guest",
    "partySize": 4,
    "partyType": "Boys Group"
})

print(f"Status: {verify_resp['status']}")
print(f"Transaction ID: {verify_resp['txnId']}")
print(f"Check-In OTP: {verify_resp['checkInOtp']}")
assert verify_resp["status"] == "PAID"
assert len(verify_resp["checkInOtp"]) == 4

print("\n=== 4. TEST DOOR CHECK-IN OTP VERIFICATION WITH PAID TABLE ===")
checkin_resp = post("/api/owner/verify-checkin", {
    "otp": verify_resp["checkInOtp"]
})
print(f"Check-In verification: {checkin_resp['message']}")
assert checkin_resp["success"] == True

print("\n=== 5. TEST CAFE OWNER DISCOUNT MANAGEMENT (/api/owner/update-discount) ===")
owner_secret = "OWN-DEMO-2" # Cafe Canto
update_resp = post("/api/owner/update-discount", {
    "venueId": "v2",
    "ownerSecret": owner_secret,
    "enabled": True,
    "discountPercent": 20,
    "minSpendPaise": 25000
})
print(f"Owner update result: {update_resp['message']}")
assert update_resp["discountConfig"]["discountPercent"] == 20

print("\n>>> ALL PAYMENT & ZERO-LOSS DISCOUNT INVARIANTS PASSED WITH 100% SUCCESS! <<<")
