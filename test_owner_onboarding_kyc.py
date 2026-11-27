import json
import threading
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

def base_payload():
    return {
        "name": "Test KYC Cafe",
        "hubArea": "Rajpur Road",
        "address": "123 Rajpur Road, Dehradun",
        "phone": "+91 98765 43210",
        "openTime": "08:30",
        "closeTime": "23:30",
        "menu": [
            {"name": "Tandoori Paneer Platter", "pricePaise": 22000, "group": "main", "rating": 4.8},
            {"name": "Fresh Lime Soda", "pricePaise": 6000, "group": "beverage", "rating": 4.7}
        ],
        "tableConfig": {"twoSeaters": 1, "fourSeaters": 1, "sixSeaters": 0},
        "kycDetails": {
            "fssaiNumber": "12624005000123",
            "panNumber": "ABCDE1234F",
            "gstin": "05ABCDE1234F1Z5",
            "businessType": "Sole Proprietorship",
            "ownerEmail": "owner@testcafe.in"
        },
        "payoutDetails": {
            "accountHolder": "Test KYC Cafe",
            "accountNumber": "50100234567890",
            "ifscCode": "HDFC0001234",
            "upiId": "testcafe@hdfcbank"
        },
        "termsAccepted": {
            "accuracyKyc": True,
            "payoutCommission": True,
            "platformPolicyRead": True
        }
    }

def run_tests():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    orig_data = server.load_data()
    try:
        data = server.load_data()
        tok_owner = server.generate_session_token("kyc-owner-1", "owner")
        tok_dev = server.generate_session_token("kyc-dev-1", "dev")
        data.setdefault("sessions", {})
        data["sessions"][tok_owner] = {"userId": "kyc-owner-1", "role": "owner", "linkedVenueId": None}
        data["sessions"][tok_dev] = {"userId": "kyc-dev-1", "role": "dev", "linkedVenueId": None}
        server.save_data(data)

        # 1. Invalid FSSAI
        p = base_payload()
        p["kycDetails"]["fssaiNumber"] = "123"
        code, resp = make_req(f"{base}/api/owner/register", "POST", p, token=tok_owner)
        assert code == 400 and resp.get("error", "").startswith("INVALID_FSSAI"), (code, resp)

        # 2. Invalid PAN
        p = base_payload()
        p["kycDetails"]["panNumber"] = "BADPAN"
        code, resp = make_req(f"{base}/api/owner/register", "POST", p, token=tok_owner)
        assert code == 400 and resp.get("error", "").startswith("INVALID_PAN"), (code, resp)

        # 3. Invalid IFSC
        p = base_payload()
        p["payoutDetails"]["ifscCode"] = "BADIFSC"
        code, resp = make_req(f"{base}/api/owner/register", "POST", p, token=tok_owner)
        assert code == 400 and resp.get("error", "").startswith("INVALID_BANK_DETAILS"), (code, resp)

        # 4. Unchecked 3rd T&C box
        p = base_payload()
        p["termsAccepted"]["platformPolicyRead"] = False
        code, resp = make_req(f"{base}/api/owner/register", "POST", p, token=tok_owner)
        assert code == 400 and resp.get("error", "").startswith("TERMS_NOT_ACCEPTED"), (code, resp)

        # 5. Valid registration
        p = base_payload()
        code, resp = make_req(f"{base}/api/owner/register", "POST", p, token=tok_owner)
        assert code == 200 and resp.get("success") and resp.get("totalTables") == 2, (code, resp)
        venue_id = resp["venueId"]
        assert resp.get("kycStatus") == "pending_review"

        # 6. Public /api/venues strips sensitive KYC & Bank fields
        code, vresp = make_req(f"{base}/api/venues?budget=50000")
        assert code == 200
        v_pub = next((v for v in vresp["venues"] if v["id"] == venue_id), None)
        assert v_pub is not None
        for secret_key in ("ownerSecret", "kycDetails", "payoutDetails", "termsAccepted"):
            assert secret_key not in v_pub, f"Leaked {secret_key}!"

        # 7. Custom table cap (2 tables total) enforced on /api/reserve
        for i in range(2):
            code, rresp = make_req(f"{base}/api/reserve", "POST", {"venueId": venue_id, "guestName": f"G{i}", "partySize": 2})
            assert code == 200, (i, code, rresp)
        code, rresp = make_req(f"{base}/api/reserve", "POST", {"venueId": venue_id, "guestName": "G3", "partySize": 2})
        assert code == 409 and "All 2 tables" in rresp.get("error", ""), (code, rresp)

        # 8. Dev approves venue
        code, aresp = make_req(f"{base}/api/dev/approve-venue", "POST", {"venueId": venue_id, "status": "verified"}, token=tok_dev)
        assert code == 200 and aresp.get("kycStatus") == "verified", (code, aresp)

        print("ALL OWNER ONBOARDING KYC + T&C + TABLE TESTS PASSED!")
    finally:
        server.save_data(orig_data)
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
