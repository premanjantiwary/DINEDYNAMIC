import unittest
import urllib.request
import urllib.error
import json
import time

BASE_URL = "http://localhost:5000"

def post_json(path, data):
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def get_json(path):
    try:
        with urllib.request.urlopen(f"{BASE_URL}{path}") as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

class TestSplitBill(unittest.TestCase):
    def test_01_equal_split_exact_paise(self):
        # ₹100.00 split among payer + 2 friends = 3 people -> 33.34 + 33.33 + 33.33
        status, data = post_json("/api/split/create", {
            "orderId": f"ORD-{int(time.time())}",
            "venueId": "v2",
            "venueName": "Café Canto",
            "payerName": "Aryan",
            "totalPaise": 10000,
            "splitMode": "equal",
            "includePayer": True,
            "friends": [
                {"name": "Priya", "phone": "9876543210"},
                {"name": "Rohan", "phone": "9876543211"}
            ]
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["success"])
        split = data["split"]
        self.assertEqual(split["payerSharePaise"], 3334)
        self.assertEqual(split["participants"][0]["sharePaise"], 3333)
        self.assertEqual(split["participants"][0]["shareFormatted"], "33.33")
        self.assertEqual(split["participants"][1]["sharePaise"], 3333)
        self.assertIn("wa.me/919876543210", split["participants"][0]["whatsappUrl"])
        print("  ✓ test_01_equal_split_exact_paise: ₹100.00 -> ₹33.34 + ₹33.33 + ₹33.33")

        # Lookup by friend's phone
        st2, d2 = get_json("/api/split/status?phone=9876543210")
        self.assertEqual(st2, 200)
        self.assertTrue(any(r["splitId"] == split["splitId"] for r in d2["pendingRequests"]))
        print("  ✓ test_01_friend_lookup: Priya's pending ₹33.33 notification found by phone.")

        # Mark Priya as paid
        pt_id = split["participants"][0]["id"]
        st3, d3 = post_json("/api/split/mark-paid", {"splitId": split["splitId"], "participantId": pt_id})
        self.assertEqual(st3, 200)
        self.assertEqual(d3["split"]["participants"][0]["status"], "paid")
        print("  ✓ test_01_mark_paid: Priya marked as PAID.")

    def test_02_custom_split_validation(self):
        # Mismatching total should fail 400
        status, data = post_json("/api/split/create", {
            "venueName": "Café Canto",
            "totalPaise": 50000,
            "splitMode": "custom",
            "includePayer": False,
            "friends": [
                {"name": "Friend A", "phone": "9999988888", "sharePaise": 20000}
            ]
        })
        self.assertEqual(status, 400)
        self.assertIn("SHARE_MISMATCH", data["error"])
        print("  ✓ test_02_custom_split_validation: Rejected mismatched custom split.")

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("RUNNING DINEDYNAMIC POST-PAYMENT SPLIT BILL TEST SUITE")
    print("=" * 60)
    unittest.main(verbosity=2)
