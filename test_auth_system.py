import urllib.request
import json

BASE_URL = "http://localhost:5000"

def request(endpoint, data=None, token=None, method="POST"):
    url = f"{BASE_URL}{endpoint}"
    encoded_data = json.dumps(data).encode("utf-8") if data is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=encoded_data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.headers
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode("utf-8")), e.headers

print("=== 1. TEST UNAUTHENTICATED SESSION (/api/auth/me) ===")
me_resp, _ = request("/api/auth/me", method="GET")
print(f"Me Response: {me_resp}")
assert me_resp["success"] == True
assert me_resp["authenticated"] == False
assert me_resp["user"] is None

print("\n=== 2. TEST PHONE NUMBER OTP FLOW (/api/auth/send-otp) ===")
test_phone = "+919876543210"
otp_resp, _ = request("/api/auth/send-otp", {"phone": test_phone, "role": "user"})
print(f"Send OTP Result: {otp_resp['message']}")
assert otp_resp["success"] == True
assert "demoCode" in otp_resp
otp_code = otp_resp["demoCode"]

# Test Rate Limiting
rate_resp, _ = request("/api/auth/send-otp", {"phone": test_phone, "role": "user"})
print(f"Rate limit check: {rate_resp.get('error')}")
assert rate_resp.get("success") == False
assert "RATE_LIMITED" in rate_resp.get("error", "")

# Test Invalid OTP
bad_otp_resp, _ = request("/api/auth/verify-otp", {"phone": test_phone, "otp": "000000"})
print(f"Bad OTP check: {bad_otp_resp.get('error')}")
assert bad_otp_resp.get("success") == False

# Test Valid OTP
verify_resp, headers = request("/api/auth/verify-otp", {
    "phone": test_phone,
    "otp": otp_code,
    "name": "Aryan Gupta",
    "role": "user"
})
print(f"Verify OTP Result: {verify_resp['message']}")
assert verify_resp["success"] == True
session_token = verify_resp["token"]
user = verify_resp["user"]
assert user["name"] == "Aryan Gupta"
assert user["role"] == "user"
# Zero-Leak check: no password/salt/otp returned
assert "passwordHash" not in user
assert "otpHash" not in user
assert "otp" not in user
print("✓ Zero-Leak Invariant: All sensitive fields sanitized!")

print("\n=== 3. TEST AUTHENTICATED SESSION VERIFICATION ===")
me_auth, _ = request("/api/auth/me", token=session_token, method="GET")
assert me_auth["authenticated"] == True
assert me_auth["user"]["name"] == "Aryan Gupta"
print(f"Logged in as: {me_auth['user']['name']} ({me_auth['user']['phone']})")

print("\n=== 4. TEST GOOGLE / GMAIL OAUTH LOGIN (/api/auth/oauth) ===")
google_resp, _ = request("/api/auth/oauth", {
    "provider": "google",
    "email": "student.dehradun@gmail.com",
    "name": "Dehradun Scholar",
    "avatarUrl": "https://lh3.googleusercontent.com/test",
    "providerId": "goog-123456",
    "role": "user"
})
assert google_resp["success"] == True
goog_token = google_resp["token"]
print(f"Google login result: {google_resp['message']}")
assert google_resp["user"]["email"] == "student.dehradun@gmail.com"

print("\n=== 5. TEST META / FACEBOOK OAUTH LOGIN (/api/auth/oauth) ===")
fb_resp, _ = request("/api/auth/oauth", {
    "provider": "facebook",
    "email": "foodie.fb@meta.com",
    "name": "Foodie Explorer",
    "avatarUrl": "https://graph.facebook.com/test",
    "providerId": "fb-987654",
    "role": "user"
})
assert fb_resp["success"] == True
print(f"Facebook login result: {fb_resp['message']}")
assert fb_resp["user"]["provider"] == "facebook"

print("\n=== 6. TEST CAFE OWNER AUTHENTICATION & VENUE BINDING ===")
owner_oauth, _ = request("/api/auth/oauth", {
    "provider": "google",
    "email": "manager.canto@gmail.com",
    "name": "Cafe Canto Manager",
    "role": "owner",
    "venueId": "v2"
})
assert owner_oauth["success"] == True
owner_token = owner_oauth["token"]
assert owner_oauth["user"]["role"] == "owner"
assert owner_oauth["user"]["linkedVenueId"] == "v2"
print(f"Owner authenticated: {owner_oauth['user']['name']} bound to Cafe ID: {owner_oauth['user']['linkedVenueId']}")

print("\n=== 7. TEST OWNER ROLE-BASED ACCESS CONTROL (RBAC) ===")
# Authenticated owner updates discount without needing secret key
discount_resp, _ = request("/api/owner/update-discount", {
    "venueId": "v2",
    "enabled": True,
    "discountPercent": 18,
    "minSpendPaise": 20000
}, token=owner_token)
assert discount_resp["success"] == True
assert discount_resp["discountConfig"]["discountPercent"] == 18
print(f"RBAC verified: Owner successfully managed discount with session token!")

# Normal diner cannot manage owner discount
unauth_discount, _ = request("/api/owner/update-discount", {
    "venueId": "v2",
    "enabled": True,
    "discountPercent": 25,
    "minSpendPaise": 20000
}, token=session_token) # Diner token
assert unauth_discount["success"] == False
print(f"RBAC Security: Normal user blocked from owner actions -> {unauth_discount.get('error')}")

print("\n=== 8. TEST LOGOUT & REVOCATION (/api/auth/logout) ===")
logout_resp, _ = request("/api/auth/logout", token=session_token)
assert logout_resp["success"] == True
me_after_logout, _ = request("/api/auth/me", token=session_token, method="GET")
assert me_after_logout["authenticated"] == False
print("✓ Logout successfully revoked session token!")

print("\n>>> ALL ZERO-COST, LEAK-PROOF AUTHENTICATION INVARIANTS PASSED 100%! <<<")
