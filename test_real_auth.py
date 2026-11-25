import unittest
import urllib.request
import urllib.error
import json
import time

BASE_URL = "http://localhost:5000"

def post_json(path, data, token=None):
    url = f"{BASE_URL}{path}"
    body = json.dumps(data).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
            cookie = resp.headers.get("Set-Cookie", "")
            return resp.status, json.loads(raw), cookie
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw), ""
        except Exception:
            return e.code, {"error": raw}, ""

def get_json(path, token=None, cookie=None):
    url = f"{BASE_URL}{path}"
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"error": raw}

class TestRealAuth(unittest.TestCase):

    def test_01_smtp_status(self):
        status, data = get_json("/api/auth/smtp-status")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertIn("configured", data)
        self.assertEqual(data.get("host"), "smtp.gmail.com")
        self.assertEqual(data.get("port"), 587)
        print("  ✓ test_01_smtp_status: Endpoint active and responsive.")

    def test_02_email_otp_send_and_verify(self):
        test_email = f"diner.test.{int(time.time())}@gmail.com"
        
        # 1. Send OTP
        status, data, _ = post_json("/api/auth/send-otp", {"identifier": test_email, "role": "user"})
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("channel"), "email")
        self.assertEqual(data.get("target"), test_email)
        code = data.get("demoCode")
        self.assertTrue(code and len(code) == 6)
        print(f"  ✓ test_02_email_otp_send: Generated 6-digit OTP for {test_email}.")

        # 2. Rate limit test
        status_rl, data_rl, _ = post_json("/api/auth/send-otp", {"identifier": test_email, "role": "user"})
        self.assertEqual(status_rl, 429)
        self.assertIn("RATE_LIMITED", data_rl.get("error", ""))
        print("  ✓ test_02_email_otp_rate_limiting: Rate limiting correctly triggered on rapid request.")

        # 3. Verify with wrong OTP
        status_err, data_err, _ = post_json("/api/auth/verify-otp", {"identifier": test_email, "otp": "000000"})
        self.assertEqual(status_err, 400)
        self.assertIn("INVALID_OTP", data_err.get("error", ""))
        print("  ✓ test_02_email_otp_invalid_rejection: Rejected incorrect code.")

        # 4. Verify with correct OTP
        status_ok, data_ok, cookie = post_json("/api/auth/verify-otp", {"identifier": test_email, "otp": code, "role": "user"})
        self.assertEqual(status_ok, 200)
        self.assertTrue(data_ok.get("success"))
        token = data_ok.get("token")
        self.assertTrue(token)
        user = data_ok.get("user")
        self.assertEqual(user.get("email"), test_email)
        self.assertEqual(user.get("provider"), "gmail_otp")
        self.assertNotIn("passwordHash", user)
        self.assertNotIn("otpHash", user)
        self.assertIn("session_token=", cookie)
        print(f"  ✓ test_02_email_otp_verification: Successfully verified {test_email} and issued HMAC session.")

        # 5. Check session with /api/auth/me
        status_me, data_me = get_json("/api/auth/me", token=token)
        self.assertEqual(status_me, 200)
        self.assertTrue(data_me.get("authenticated"))
        self.assertEqual(data_me["user"]["email"], test_email)
        print("  ✓ test_02_email_session_me: Authenticated session confirmed via /api/auth/me.")

    def test_03_phone_otp_send_and_verify(self):
        test_phone = f"98765{int(time.time()) % 100000:05d}"
        
        # 1. Send OTP
        status, data, _ = post_json("/api/auth/send-otp", {"identifier": test_phone, "role": "user"})
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("channel"), "phone")
        self.assertIn("wa.me", data.get("whatsappLink", ""))
        code = data.get("demoCode")
        self.assertTrue(code and len(code) == 6)
        print(f"  ✓ test_03_phone_otp_send: Generated WhatsApp deep link and 6-digit code for {test_phone}.")

        # 2. Verify with correct OTP
        status_ok, data_ok, _ = post_json("/api/auth/verify-otp", {"identifier": test_phone, "otp": code, "role": "user"})
        self.assertEqual(status_ok, 200)
        self.assertTrue(data_ok.get("success"))
        user = data_ok.get("user")
        self.assertIn(test_phone, user.get("phone", ""))
        self.assertEqual(user.get("provider"), "phone_otp")
        print(f"  ✓ test_03_phone_otp_verify: Verified phone user successfully.")

    def test_04_owner_role_registration_with_otp(self):
        owner_email = f"cafeowner.{int(time.time())}@gmail.com"
        
        # Send OTP
        status, data, _ = post_json("/api/auth/send-otp", {"identifier": owner_email, "role": "owner", "venueId": "v2"})
        self.assertEqual(status, 200)
        code = data.get("demoCode")
        
        # Verify as Cafe Owner
        status_ok, data_ok, _ = post_json("/api/auth/verify-otp", {
            "identifier": owner_email,
            "otp": code,
            "name": "Owner Ramesh",
            "role": "owner",
            "venueId": "v2"
        })
        self.assertEqual(status_ok, 200)
        user = data_ok.get("user")
        self.assertEqual(user.get("role"), "owner")
        self.assertEqual(user.get("linkedVenueId"), "v2")
        print("  ✓ test_04_owner_role_registration: Cafe owner authenticated with linked venueId v2.")

    def test_05_logout(self):
        test_email = f"logout.{int(time.time())}@gmail.com"
        _, data, _ = post_json("/api/auth/send-otp", {"identifier": test_email})
        code = data.get("demoCode")
        _, data_ok, cookie = post_json("/api/auth/verify-otp", {"identifier": test_email, "otp": code})
        token = data_ok.get("token")
        
        # Logout
        status_lo, data_lo, _ = post_json("/api/auth/logout", {}, token=token)
        self.assertEqual(status_lo, 200)
        self.assertTrue(data_lo.get("success"))

        # Verify session is dead
        status_chk, data_chk = get_json("/api/auth/me", token=token)
        self.assertFalse(data_chk.get("authenticated"))
        print("  ✓ test_05_logout: Successfully logged out and revoked session token.")

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("RUNNING DINEDYNAMIC REAL AUTHENTICATION TEST SUITE")
    print("=" * 60)
    unittest.main(verbosity=2)
