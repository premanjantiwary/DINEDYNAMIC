import base64
import io
import json
import os
import re
import time

import joblib
import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE_DIR, "models")
MODEL_PATH = os.path.join(MODEL_DIR, "dish_classifier.pkl")
TRAINING_LOG_PATH = os.path.join(BASE_DIR, "ml_training_data.jsonl")

_CACHED_MODEL = None
_CACHED_META = {}
_OCR_ENGINE = None


def _get_ocr():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def build_indian_cafe_corpus():
    """
    Build a large, high-coverage Indian cafe, bakery, hotel & restaurant dish dataset
    across 5 classes: main, beverage, snack, dessert, noise.
    """
    samples = []

    main_bases = [
        "Paneer Tikka", "Butter Chicken", "Dal Makhani", "Kadai Paneer", "Shahi Paneer",
        "Chole Bhature", "Rajma Chawal", "Veg Biryani", "Chicken Biryani", "Mutton Rogan Josh",
        "Aloo Paratha", "Gobi Paratha", "Paneer Paratha", "Keema Paratha", "Stuffed Kulcha",
        "Masala Dosa", "Rava Dosa", "Mysore Masala Dosa", "Uttapam", "Idli Sambar",
        "Margherita Pizza", "Farmhouse Pizza", "Pepperoni Pizza", "Cheese Burst Pizza", "Wood Fired Pizza",
        "White Sauce Pasta", "Red Sauce Pasta", "Arrabbiata Penne", "Alfredo Spaghetti", "Mac and Cheese",
        "Veg Club Sandwich", "Grilled Chicken Sandwich", "Paneer Tikka Sandwich", "Bombay Masala Sandwich",
        "Classic Veg Burger", "Crispy Chicken Burger", "Double Cheese Burger", "Aloo Tikki Burger",
        "Veg Hakka Noodles", "Chilli Garlic Noodles", "Schezwan Fried Rice", "Manchurian Gravy",
        "Veg Thali", "Special Student Thali", "Deluxe Maharaja Thali", "Pav Bhaji", "Chole Kulche",
        "Maggi Masala", "Cheese Maggi", "Pahadi Maggi Bowl", "Egg Bhurji", "Omelette Toast",
        "Grilled Fish", "Chicken Tikka Roll", "Paneer Kathi Roll", "Falafel Wrap", "Burrito Bowl",
        "Caesar Salad", "Quinoa Bowl", "Palak Paneer", "Malai Kofta", "Butter Naan Combo"
    ]
    main_prefixes = ["", "Special ", "Classic ", "Tandoori ", "Pahadi ", "Cheesy ", "Chef's ", "Home Style ", "Spicy ", "Smoked "]
    for b in main_bases:
        for p in main_prefixes[:4]:
            samples.append((f"{p}{b}".strip(), "main"))
        samples.append((f"{b} Bowl", "main"))
        samples.append((f"{b} Platter", "main"))

    bev_bases = [
        "Masala Chai", "Adrak Chai", "Kulhad Chai", "Elaichi Tea", "Ginger Lemon Tea",
        "Green Tea", "Darjeeling Tea", "Kashmiri Kahwa", "Iced Tea", "Peach Iced Tea",
        "Lemon Iced Tea", "Espresso", "Americano", "Cappuccino", "Cafe Latte",
        "Flat White", "Mocha", "Caramel Macchiato", "Cold Coffee", "Hazelnut Cold Coffee",
        "Classic Cold Brew", "Vietnamese Iced Coffee", "Filter Coffee", "Hot Chocolate",
        "Belgian Hot Chocolate", "Oreo Shake", "KitKat Shake", "Chocolate Shake", "Strawberry Shake",
        "Mango Shake", "Banana Smoothie", "Berry Smoothie", "Mint Mojito", "Virgin Mojito",
        "Blue Lagoon", "Fresh Lime Soda", "Masala Shikanji", "Sweet Lassi", "Mango Lassi",
        "Buttermilk Chaas", "Watermelon Juice", "Orange Juice", "Pineapple Juice", "Aam Panna",
        "Kombucha", "Matcha Latte", "Frappe", "Irish Coffee", "Sparkling Water"
    ]
    bev_prefixes = ["", "Iced ", "Hot ", "Classic ", "Signature ", "Artisan ", "Chilled ", "Double "]
    for b in bev_bases:
        for p in bev_prefixes[:4]:
            samples.append((f"{p}{b}".strip(), "beverage"))

    snack_bases = [
        "French Fries", "Peri Peri Fries", "Cheesy Fries", "Loaded Nachos", "Cheese Nachos",
        "Garlic Bread", "Cheese Garlic Bread", "Bruschetta", "Veg Momos", "Tandoori Momos",
        "Kurkure Momos", "Paneer Momos", "Chicken Momos", "Spring Rolls", "Crispy Corn",
        "Chilli Potato", "Honey Chilli Potato", "Chilli Paneer Dry", "Chicken Lollipop",
        "Chicken Wings", "Fish Fingers", "Onion Rings", "Mozzarella Sticks", "Samosa",
        "Punjabi Samosa", "Bun Maska", "Aloo Pakora", "Paneer Pakora", "Bread Pakora",
        "Hara Bhara Kabab", "Dahi Ke Kebab", "Seekh Kebab", "Poha", "Vada Pav",
        "Peanut Masala", "Papad", "Masala Papad", "Cheese Balls", "Potato Wedges",
        "Falafel Bites", "Hummus Pita", "Tacos", "Quesadilla", "Popcorn Chicken"
    ]
    snack_prefixes = ["", "Crispy ", "Spicy ", "Loaded ", "Steamed ", "Fried ", "Tandoori "]
    for b in snack_bases:
        for p in snack_prefixes[:4]:
            samples.append((f"{p}{b}".strip(), "snack"))

    dessert_bases = [
        "Chocolate Brownie", "Walnut Brownie", "Sizzling Brownie", "Tiramisu", "Blueberry Cheesecake",
        "New York Cheesecake", "Biscoff Cheesecake", "Red Velvet Pastry", "Chocolate Truffle Cake",
        "Black Forest Pastry", "Belgian Waffle", "Nutella Waffle", "Banana Pancake", "Maple Pancake",
        "Choco Lava Cake", "Gulab Jamun", "Rasmalai", "Gajar Ka Halwa", "Moong Dal Halwa",
        "Kulfi", "Matka Kulfi", "Vanilla Ice Cream", "Chocolate Ice Cream", "Sundae",
        "Apple Pie", "Croissant", "Pain au Chocolat", "Cinnamon Roll", "Donut",
        "Macaron", "Mousse", "Chocolate Mousse", "Fruit Custard", "Banoffee Pie",
        "Churros", "Muffin", "Blueberry Muffin", "Cupcake", "Tres Leches"
    ]
    dessert_prefixes = ["", "Warm ", "Classic ", "Belgian ", "Homemade ", "Rich "]
    for b in dessert_bases:
        for p in dessert_prefixes[:4]:
            samples.append((f"{p}{b}".strip(), "dessert"))

    noise_lines = [
        "Menu", "Food Menu", "Beverage Menu", "Cafe Menu", "Welcome", "Thank You",
        "GST 5% Extra", "Taxes Extra as Applicable", "All Prices in INR", "Prices are in Rupees",
        "Service Charge 10%", "Free WiFi Available", "Ask Staff for WiFi Password",
        "Open Daily 9 AM to 11 PM", "Timings 10:00 AM - 10:30 PM", "No Outside Food Allowed",
        "Follow us on Instagram", "Order Online", "Contact Us", "Phone Number",
        "Rajpur Road Dehradun", "Jakhan Dehradun", "Clock Tower", "Page 1 of 2", "Page 2 of 2",
        "Jain Option Available", "Vegan Friendly", "Chef Recommendations", "Starters",
        "Main Course", "Beverages", "Desserts", "Snacks & Sides", "Combos & Platters",
        "Hot Drinks", "Cold Drinks", "Shakes & Coolers", "Breads & Rice", "Chinese",
        "Continental", "Italian", "North Indian", "South Indian", "FSSAI License",
        "Please Wait 15 Minutes", "Self Service", "Pay at Counter", "Scan QR to Pay"
    ]
    for n in noise_lines:
        samples.append((n, "noise"))
        samples.append((n.upper(), "noise"))
        samples.append((f"--- {n} ---", "noise"))

    # Merge any owner-verified training samples collected from live onboarding
    if os.path.exists(TRAINING_LOG_PATH):
        try:
            with open(TRAINING_LOG_PATH, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    name = str(row.get("name", "")).strip()
                    grp = str(row.get("group", "")).strip().lower()
                    if name and grp in ("main", "beverage", "snack", "dessert", "noise"):
                        samples.append((name, grp))
        except Exception:
            pass

    return samples


def train_and_save_model():
    os.makedirs(MODEL_DIR, exist_ok=True)
    samples = build_indian_cafe_corpus()
    texts = [s[0] for s in samples]
    labels = [s[1] for s in samples]

    X_train, X_test, y_train, y_test = train_test_split(
        texts, labels, test_size=0.2, random_state=42, stratify=labels
    )

    features = FeatureUnion([
        ("word_tfidf", TfidfVectorizer(ngram_range=(1, 2), lowercase=True, sublinear_tf=True)),
        ("char_tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True, sublinear_tf=True)),
    ])
    pipeline = Pipeline([
        ("features", features),
        ("clf", LogisticRegression(C=3.5, max_iter=1000))
    ])

    pipeline.fit(X_train, y_train)
    val_acc = float(pipeline.score(X_test, y_test))

    # Refit on 100% of samples for production inference
    pipeline.fit(texts, labels)

    meta = {
        "accuracy": round(val_acc, 4),
        "sampleCount": len(samples),
        "classes": sorted(list(set(labels))),
        "trainedAt": time.time()
    }
    joblib.dump({"pipeline": pipeline, "meta": meta}, MODEL_PATH)

    global _CACHED_MODEL, _CACHED_META
    _CACHED_MODEL = pipeline
    _CACHED_META = meta
    return meta


def get_dish_model():
    global _CACHED_MODEL, _CACHED_META
    if _CACHED_MODEL is not None:
        return _CACHED_MODEL, _CACHED_META
    if os.path.exists(MODEL_PATH):
        try:
            bundle = joblib.load(MODEL_PATH)
            _CACHED_MODEL = bundle["pipeline"]
            _CACHED_META = bundle.get("meta", {})
            return _CACHED_MODEL, _CACHED_META
        except Exception:
            pass
    meta = train_and_save_model()
    return _CACHED_MODEL, meta


def classify_dish(name):
    model, _ = get_dish_model()
    probs = model.predict_proba([name])[0]
    classes = model.classes_
    best_idx = int(np.argmax(probs))
    return str(classes[best_idx]), float(probs[best_idx])


def record_training_samples(menu_items):
    if not menu_items:
        return 0
    added = 0
    with open(TRAINING_LOG_PATH, "a", encoding="utf-8") as f:
        for item in menu_items:
            name = str(item.get("name", "")).strip()
            grp = str(item.get("group", "main")).strip().lower()
            if name and grp in ("main", "beverage", "snack", "dessert"):
                f.write(json.dumps({"name": name, "group": grp, "ts": time.time()}) + "\n")
                added += 1
    return added


def _preprocess_pil_image(img):
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    if max(w, h) < 1200:
        scale = 1200.0 / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(img)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = ImageEnhance.Sharpness(gray).enhance(1.6)
    return gray.convert("RGB")


def _extract_rows_from_ocr_boxes(ocr_result, img_width):
    """
    Spatial 1-column / 2-column row pairing from RapidOCR boxes:
    Groups OCR tokens by Y-coordinate into visual rows and joins tokens left-to-right.
    """
    if not ocr_result:
        return []

    tokens = []
    for entry in ocr_result:
        box, text, conf = entry[0], str(entry[1]).strip(), float(entry[2])
        if not text or conf < 0.35:
            continue
        xs = [pt[0] for pt in box]
        ys = [pt[1] for pt in box]
        cx = sum(xs) / 4.0
        cy = sum(ys) / 4.0
        h = max(ys) - min(ys)
        tokens.append({"text": text, "cx": cx, "cy": cy, "x_min": min(xs), "h": max(10.0, h)})

    if not tokens:
        return []

    # Detect 2-column layout if prices appear on both left half and right half
    mid_x = img_width / 2.0
    left_prices = sum(1 for t in tokens if t["cx"] < mid_x and re.search(r"\d{2,4}", t["text"]))
    right_prices = sum(1 for t in tokens if t["cx"] >= mid_x and re.search(r"\d{2,4}", t["text"]))
    columns = (
        [[t for t in tokens if t["cx"] < mid_x], [t for t in tokens if t["cx"] >= mid_x]]
        if (left_prices >= 3 and right_prices >= 3)
        else [tokens]
    )

    lines = []
    for col in columns:
        if not col:
            continue
        col.sort(key=lambda t: t["cy"])
        rows = []
        for tok in col:
            placed = False
            for row in rows:
                avg_y = sum(r["cy"] for r in row) / len(row)
                tol = max(12.0, tok["h"] * 0.65)
                if abs(tok["cy"] - avg_y) <= tol:
                    row.append(tok)
                    placed = True
                    break
            if not placed:
                rows.append([tok])
        for row in rows:
            row.sort(key=lambda t: t["x_min"])
            lines.append(" ".join(t["text"] for t in row))
    return lines


def _parse_dish_lines(lines):
    dishes = []
    printed_combos = []
    seen = set()

    for raw_line in lines:
        line = re.sub(r"[•·…_.]{2,}", " ", raw_line).strip()
        if not line or len(line) < 4:
            continue

        # Match "Dish Name   ₹180" or "Dish Name - 180" or "Dish Name 180/-"
        m = re.match(
            r"^([A-Za-z0-9 &+'(),/\-]+?)\s*(?:[-:]|\s+)\s*(?:₹|Rs\.?|INR)?\s*(\d{2,4})(?:\s*/-)?(?:\s*,\s*(main|beverage|snack|dessert))?$",
            line,
            re.IGNORECASE
        )
        if not m:
            continue

        name = m.group(1).strip(" -:|.")
        price_rs = int(m.group(2))
        explicit_grp = (m.group(3) or "").lower()

        if len(name) < 3 or price_rs < 10 or price_rs > 9999:
            continue
        if name.lower() in seen:
            continue

        pred_grp, conf = classify_dish(name)
        if not explicit_grp and pred_grp == "noise" and conf >= 0.55:
            continue

        final_grp = explicit_grp if explicit_grp in ("main", "beverage", "snack", "dessert") else (
            pred_grp if pred_grp != "noise" else "main"
        )
        seen.add(name.lower())

        # Detect pre-printed menu combos
        low_name = name.lower()
        if any(k in low_name for k in ("combo", "thali", "meal", "platter")) and ("+" in name or "&" in name or "thali" in low_name):
            parts = [p.strip() for p in re.split(r"\+|&|with", name) if p.strip()]
            printed_combos.append({
                "name": name,
                "items": parts if len(parts) >= 2 else [name],
                "pricePaise": price_rs * 100
            })
        else:
            dishes.append({
                "name": name,
                "pricePaise": price_rs * 100,
                "group": final_grp,
                "mlConfidence": round(conf, 2),
                "rating": 4.8
            })

    return dishes, printed_combos


def scan_menu_local(file_name, file_type, file_data):
    """
    100% self-hosted DineDynamic Personal ML Menu Scanner:
    - Image / PDF -> PyMuPDF / Pillow preprocessing -> RapidOCR spatial row pairing -> Trained TF-IDF Classifier
    - Text / CSV -> Direct line parsing + Trained TF-IDF Classifier
    """
    get_dish_model()
    lines = []

    if isinstance(file_data, str) and file_data:
        if file_data.startswith("data:") and ";base64," in file_data:
            header, b64_part = file_data.split(";base64,", 1)
            mime = header[5:].split(";")[0].strip().lower()
            raw_bytes = base64.b64decode(b64_part)

            if any(t in mime for t in ("text/", "json", "csv")):
                lines = raw_bytes.decode("utf-8", errors="ignore").splitlines()
            elif mime == "application/pdf" or str(file_name).lower().endswith(".pdf"):
                import fitz
                doc = fitz.open(stream=raw_bytes, filetype="pdf")
                ocr = _get_ocr()
                for page_idx in range(min(len(doc), 5)):
                    pix = doc[page_idx].get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    proc = _preprocess_pil_image(img)
                    res, _ = ocr(np.array(proc))
                    lines.extend(_extract_rows_from_ocr_boxes(res, proc.width))
            elif mime.startswith("image/"):
                img = Image.open(io.BytesIO(raw_bytes))
                proc = _preprocess_pil_image(img)
                ocr = _get_ocr()
                res, _ = ocr(np.array(proc))
                lines = _extract_rows_from_ocr_boxes(res, proc.width)
        else:
            lines = file_data.splitlines()

    dishes, printed_combos = _parse_dish_lines(lines)
    return dishes, printed_combos


if __name__ == "__main__":
    meta = train_and_save_model()
    print("Trained DineDynamic Personal ML Model:", json.dumps(meta))
