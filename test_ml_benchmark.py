import base64
import io
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from PIL import Image, ImageDraw, ImageFont
import ml_engine
import server

def make_req(url, method="GET", body=None):
    headers = {"Content-Type": "application/json"}
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))

def make_two_col_menu_png():
    img = Image.new("RGB", (1300, 600), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=26)
    left_lines = [
        "MAIN COURSE",
        "Kadai Paneer          220",
        "Hyderabadi Biryani    260",
        "Tandoori Momos        140",
        "GST 5% Extra",
    ]
    right_lines = [
        "BEVERAGES & DESSERTS",
        "Hazelnut Cold Coffee  150",
        "Mint Mojito           110",
        "Belgian Waffle        160",
        "Free WiFi Available",
    ]
    y = 50
    for ln in left_lines:
        draw.text((50, y), ln, fill="black", font=font)
        y += 85
    y = 50
    for ln in right_lines:
        draw.text((700, y), ln, fill="black", font=font)
        y += 85
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

def run_tests():
    # 1. Unseen noisy / OCR-glitch classification benchmark
    unseen_cases = [
        ("kadh@i paneer", "main"),
        ("ch0c0late brownie", "dessert"),
        ("iced vietnamese brew", "beverage"),
        ("crispy peri fries", "snack"),
        ("All prices inclusive of 5% GST", "noise"),
        ("Ask staff for WiFi password", "noise"),
    ]
    for txt, expected in unseen_cases:
        pred, conf = ml_engine.classify_dish(txt)
        assert pred == expected, f"Failed on '{txt}': got {pred} ({conf:.2f}), expected {expected}"

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DineDynamicHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 2. Two-column menu OCR + Ensemble classification
        code, presp = make_req(f"{base}/api/owner/parse-menu", "POST", {
            "fileName": "two_col_menu.png",
            "fileType": "image/png",
            "fileData": make_two_col_menu_png()
        })
        assert code == 200 and presp["scannerMode"] == "dinedynamic_personal_ml"
        names = [d["name"].lower() for d in presp["dishes"]]
        assert len(names) >= 5, f"Expected >=5 dishes from 2-col menu, got {names}"
        assert any("waffle" in n for n in names), names
        assert not any("gst" in n or "wifi" in n for n in names), names

        # 3. ML Cart Add-On Recommender
        data = server.load_data()
        v_id = data["venues"][0]["id"]
        first_main = next(m for m in data["venues"][0]["menu"] if m["group"] == "main")
        code, rresp = make_req(f"{base}/api/ml/recommend-addons", "POST", {
            "venueId": v_id,
            "items": [first_main],
            "limit": 3
        })
        assert code == 200 and len(rresp["recommendations"]) > 0
        assert any(r["group"] in ("beverage", "snack", "dessert") for r in rresp["recommendations"]), rresp

        # 4. ML Semantic Venue Search
        code, sresp = make_req(f"{base}/api/venues?budget=50000&q=tibetan+momos+tea")
        assert code == 200 and len(sresp["venues"]) > 0
        assert "mlMatchScore" in sresp["venues"][0]

        print("ALL ADVANCED ML BENCHMARK TESTS PASSED!")
    finally:
        httpd.shutdown()

if __name__ == "__main__":
    run_tests()
