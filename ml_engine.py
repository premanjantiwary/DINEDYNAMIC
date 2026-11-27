import base64
import io
import json
import os
import random
import re
import time

import joblib
import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import VotingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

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


def _ocr_augment(text, rng):
    """Simulate real-world OCR noise (case, punctuation, spacing, common char slips)."""
    variants = [text, text.lower(), text.upper()]
    # Drop punctuation or add extra spaces
    cleaned = re.sub(r"['\".,-]", " ", text).strip()
    if cleaned != text:
        variants.append(cleaned)
    if len(text) > 6 and rng.random() < 0.35:
        variants.append(text.replace("a", "@", 1) if "a" in text else text.replace("o", "0", 1))
    return list(dict.fromkeys(variants))


def build_indian_cafe_corpus():
    """
    Build a large, diverse 5,000+ sample Indian cafe, Tibetan/Dehradun, bakery,
    hotel & restaurant corpus across 5 classes: main, beverage, snack, dessert, noise.
    """
    rng = random.Random(42)
    samples = []

    main_bases = [
        "Paneer Tikka", "Butter Chicken", "Dal Makhani", "Kadai Paneer", "Shahi Paneer",
        "Chole Bhature", "Rajma Chawal", "Veg Biryani", "Chicken Biryani", "Mutton Rogan Josh",
        "Hyderabadi Dum Biryani", "Egg Biryani", "Aloo Paratha", "Gobi Paratha", "Paneer Paratha",
        "Keema Paratha", "Mix Veg Paratha", "Stuffed Kulcha", "Amritsari Kulcha",
        "Masala Dosa", "Rava Dosa", "Mysore Masala Dosa", "Paper Dosa", "Uttapam", "Idli Sambar",
        "Margherita Pizza", "Farmhouse Pizza", "Pepperoni Pizza", "Cheese Burst Pizza", "Wood Fired Pizza",
        "Tandoori Paneer Pizza", "BBQ Chicken Pizza", "White Sauce Pasta", "Red Sauce Pasta",
        "Arrabbiata Penne", "Alfredo Spaghetti", "Pesto Pasta", "Mac and Cheese", "Lasagna",
        "Veg Club Sandwich", "Grilled Chicken Sandwich", "Paneer Tikka Sandwich", "Bombay Masala Sandwich",
        "Sourdough Avocado Toast", "Classic Veg Burger", "Crispy Chicken Burger", "Double Cheese Burger",
        "Aloo Tikki Burger", "Smash Burger", "Veg Hakka Noodles", "Chilli Garlic Noodles",
        "Schezwan Fried Rice", "Manchurian Gravy", "Thukpa Noodle Soup", "Veg Thukpa", "Chicken Thukpa",
        "Veg Thali", "Special Student Thali", "Deluxe Maharaja Thali", "Pav Bhaji", "Chole Kulche",
        "Maggi Masala", "Cheese Maggi", "Pahadi Maggi Bowl", "Egg Bhurji", "Masala Omelette",
        "Grilled Fish", "Fish and Chips", "Chicken Tikka Roll", "Paneer Kathi Roll", "Egg Roll",
        "Falafel Wrap", "Burrito Bowl", "Caesar Salad", "Greek Salad", "Quinoa Buddha Bowl",
        "Palak Paneer", "Malai Kofta", "Paneer Butter Masala", "Chicken Curry", "Kadai Chicken",
        "Butter Naan", "Garlic Naan", "Tandoori Roti", "Jeera Rice", "Dal Tadka"
    ]
    main_prefixes = ["", "Special ", "Classic ", "Tandoori ", "Pahadi ", "Cheesy ", "Chef's ", "Home Style ", "Spicy ", "Smoked ", "Desi "]
    main_suffixes = ["", " Bowl", " Platter", " Meal", " Full", " Half"]
    for b in main_bases:
        for p in main_prefixes[:5]:
            for v in _ocr_augment(f"{p}{b}".strip(), rng):
                samples.append((v, "main"))
        for suf in main_suffixes[1:4]:
            samples.append((f"{b}{suf}", "main"))

    bev_bases = [
        "Masala Chai", "Adrak Chai", "Kulhad Chai", "Elaichi Tea", "Ginger Lemon Tea",
        "Green Tea", "Darjeeling Tea", "Kashmiri Kahwa", "Sulaimani Tea", "Iced Tea",
        "Peach Iced Tea", "Lemon Iced Tea", "Espresso", "Double Espresso", "Americano",
        "Cappuccino", "Cafe Latte", "Flat White", "Mocha", "Caramel Macchiato",
        "Cold Coffee", "Hazelnut Cold Coffee", "Classic Cold Brew", "Vietnamese Iced Coffee",
        "Filter Coffee", "Hot Chocolate", "Belgian Hot Chocolate", "Oreo Shake", "KitKat Shake",
        "Chocolate Shake", "Strawberry Shake", "Mango Shake", "Banana Smoothie", "Berry Smoothie",
        "Peanut Butter Shake", "Mint Mojito", "Virgin Mojito", "Green Apple Mojito",
        "Blue Lagoon", "Fresh Lime Soda", "Masala Shikanji", "Sweet Lassi", "Salted Lassi",
        "Mango Lassi", "Buttermilk Chaas", "Watermelon Juice", "Orange Juice", "Pineapple Juice",
        "Aam Panna", "Kombucha", "Matcha Latte", "Choco Frappe", "Irish Coffee",
        "Sparkling Water", "Mineral Water", "Coke", "Sprite", "Ginger Ale"
    ]
    bev_prefixes = ["", "Iced ", "Hot ", "Classic ", "Signature ", "Artisan ", "Chilled ", "Double ", "Desi "]
    for b in bev_bases:
        for p in bev_prefixes[:5]:
            for v in _ocr_augment(f"{p}{b}".strip(), rng):
                samples.append((v, "beverage"))

    snack_bases = [
        "French Fries", "Peri Peri Fries", "Cheesy Fries", "Loaded Nachos", "Cheese Nachos",
        "Garlic Bread", "Cheese Garlic Bread", "Bruschetta", "Veg Momos", "Tandoori Momos",
        "Kurkure Momos", "Paneer Momos", "Chicken Momos", "Steamed Tibetan Momos", "Laphing",
        "Spring Rolls", "Crispy Corn", "Chilli Potato", "Honey Chilli Potato", "Chilli Paneer Dry",
        "Chicken Lollipop", "Chicken Wings", "Fish Fingers", "Onion Rings", "Mozzarella Sticks",
        "Samosa", "Punjabi Samosa", "Bun Maska", "Aloo Pakora", "Paneer Pakora", "Bread Pakora",
        "Hara Bhara Kabab", "Dahi Ke Kebab", "Seekh Kebab", "Poha", "Vada Pav", "Dabeli",
        "Peanut Masala", "Papad", "Masala Papad", "Cheese Balls", "Potato Wedges",
        "Falafel Bites", "Hummus Pita", "Tacos", "Quesadilla", "Popcorn Chicken", "Bhel Puri", "Sev Puri"
    ]
    snack_prefixes = ["", "Crispy ", "Spicy ", "Loaded ", "Steamed ", "Fried ", "Tandoori ", "Crunchy "]
    for b in snack_bases:
        for p in snack_prefixes[:5]:
            for v in _ocr_augment(f"{p}{b}".strip(), rng):
                samples.append((v, "snack"))

    dessert_bases = [
        "Chocolate Brownie", "Walnut Brownie", "Sizzling Brownie", "Tiramisu", "Blueberry Cheesecake",
        "New York Cheesecake", "Biscoff Cheesecake", "Red Velvet Pastry", "Chocolate Truffle Cake",
        "Black Forest Pastry", "Pineapple Pastry", "Belgian Waffle", "Nutella Waffle",
        "Banana Pancake", "Maple Pancake", "Choco Lava Cake", "Gulab Jamun", "Rasmalai",
        "Gajar Ka Halwa", "Moong Dal Halwa", "Jalebi Rabri", "Kulfi", "Matka Kulfi",
        "Vanilla Ice Cream", "Chocolate Ice Cream", "Hot Fudge Sundae", "Apple Pie",
        "Butter Croissant", "Pain au Chocolat", "Cinnamon Roll", "Glazed Donut",
        "Macaron", "Chocolate Mousse", "Fruit Custard", "Banoffee Pie", "Churros",
        "Blueberry Muffin", "Chocolate Chip Cookie", "Cupcake", "Tres Leches"
    ]
    dessert_prefixes = ["", "Warm ", "Classic ", "Belgian ", "Homemade ", "Rich ", "Baked "]
    for b in dessert_bases:
        for p in dessert_prefixes[:5]:
            for v in _ocr_augment(f"{p}{b}".strip(), rng):
                samples.append((v, "dessert"))

    noise_lines = [
        "Menu", "Food Menu", "Beverage Menu", "Cafe Menu", "Welcome", "Thank You", "Visit Again",
        "GST 5% Extra", "Taxes Extra as Applicable", "All Prices in INR", "Prices are in Rupees",
        "Government Taxes Extra", "Service Charge 10%", "Free WiFi Available", "Ask Staff for WiFi Password",
        "Open Daily 9 AM to 11 PM", "Timings 10:00 AM - 10:30 PM", "No Outside Food Allowed",
        "Follow us on Instagram", "Tag us on Instagram", "Order Online", "Contact Us", "Phone Number",
        "Rajpur Road Dehradun", "Jakhan Dehradun", "Clock Tower", "Page 1 of 2", "Page 2 of 2",
        "Jain Option Available", "Vegan Friendly", "Chef Recommendations", "Starters", "Appetizers",
        "Main Course", "Beverages", "Desserts", "Snacks & Sides", "Combos & Platters",
        "Hot Drinks", "Cold Drinks", "Shakes & Coolers", "Breads & Rice", "Chinese",
        "Continental", "Italian", "North Indian", "South Indian", "FSSAI License No",
        "Please Wait 15 Minutes", "Self Service", "Pay at Counter", "Scan QR to Pay",
        "Add Extra Cheese", "Extra Dip", "Half / Full", "Veg / Non-Veg", "Serves 2",
        "Terms and Conditions Apply", "Images for Illustration Only", "Call for Home Delivery",
        "Table Reservation Available", "Minimum Order", "Happy Hours 2 PM to 5 PM"
    ]
    for n in noise_lines:
        for v in _ocr_augment(n, rng):
            samples.append((v, "noise"))
        samples.append((f"--- {n} ---", "noise"))
        samples.append((f"* {n} *", "noise"))

    # Merge owner-verified training samples collected from live onboarding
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
        ("word_tfidf", TfidfVectorizer(ngram_range=(1, 3), lowercase=True, sublinear_tf=True, min_df=1)),
        ("char_tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True, sublinear_tf=True, min_df=1)),
    ])

    ensemble = VotingClassifier(
        estimators=[
            ("lr", LogisticRegression(C=4.0, max_iter=1200)),
            ("svc", CalibratedClassifierCV(LinearSVC(C=1.5, max_iter=2000), cv=3)),
            ("nb", MultinomialNB(alpha=0.3)),
        ],
        voting="soft",
        weights=[2, 2, 1]
    )

    pipeline = Pipeline([
        ("features", features),
        ("clf", ensemble)
    ])

    pipeline.fit(X_train, y_train)
    val_acc = float(pipeline.score(X_test, y_test))

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores = cross_val_score(pipeline, texts, labels, cv=cv, n_jobs=1)
    cv_acc = float(np.mean(cv_scores))

    # Refit on 100% of samples for production inference
    pipeline.fit(texts, labels)

    meta = {
        "architecture": "VotingEnsemble(LogisticRegression + CalibratedLinearSVC + MultinomialNB) on Word+Char TF-IDF",
        "accuracy": round(val_acc, 4),
        "cvAccuracy": round(cv_acc, 4),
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
            if _CACHED_META.get("sampleCount", 0) >= 3000:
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


def recommend_cart_addons(cart_items, venue_menu, limit=3):
    """
    Personal ML Cart Recommender:
    Given dishes currently in the diner's cart, uses TF-IDF similarity + meal-balance
    scoring to recommend the best complementary dishes (e.g., beverage/snack/dessert).
    """
    if not venue_menu:
        return []

    cart_names = [str(i.get("name", "")).strip() for i in (cart_items or []) if i.get("name")]
    cart_set = {n.lower() for n in cart_names}
    cart_groups = set()
    for i in (cart_items or []):
        grp = i.get("group")
        if not grp and i.get("name"):
            grp, _ = classify_dish(i["name"])
        if grp:
            cart_groups.add(grp)

    candidates = [d for d in venue_menu if d.get("name", "").strip().lower() not in cart_set]
    if not candidates:
        return []

    # Missing meal-balance groups get a boost (if diner has main, suggest beverage/snack/dessert)
    desired_groups = {"beverage", "snack", "dessert"} - cart_groups
    if not desired_groups:
        desired_groups = {"beverage", "dessert", "main"}

    model, _ = get_dish_model()
    vec = model.named_steps["features"]
    cand_names = [c["name"] for c in candidates]
    cand_vecs = vec.transform(cand_names)

    if cart_names:
        cart_vec = vec.transform([" ".join(cart_names)])
        sims = cosine_similarity(cart_vec, cand_vecs)[0]
    else:
        sims = np.zeros(len(candidates))

    scored = []
    for idx, dish in enumerate(candidates):
        grp = dish.get("group") or classify_dish(dish["name"])[0]
        balance_boost = 0.45 if grp in desired_groups else 0.1
        rating_boost = float(dish.get("rating", 4.5)) * 0.05
        # Complementary pairing gets moderate TF-IDF similarity + strong meal balance
        score = balance_boost + rating_boost + float(sims[idx]) * 0.35
        reason = (
            "Pairs great with your meal" if grp in desired_groups
            else "Popular at this cafe"
        )
        scored.append({
            "name": dish["name"],
            "pricePaise": dish.get("pricePaise", 0),
            "group": grp,
            "mlScore": round(score, 3),
            "reason": reason
        })

    scored.sort(key=lambda x: x["mlScore"], reverse=True)
    return scored[:limit]


def smart_search_venues(query, venues):
    """
    Personal ML Semantic Venue Search:
    Ranks venues by TF-IDF character+word similarity across cafe name, tagline,
    vibe tags, hub area, and all menu dish names.
    """
    q = str(query or "").strip()
    if not q or not venues:
        return venues

    model, _ = get_dish_model()
    vec = model.named_steps["features"]

    docs = []
    for v in venues:
        menu_txt = " ".join(m.get("name", "") for m in v.get("menu", []))
        vibe_txt = " ".join(v.get("vibeTags", []))
        docs.append(f"{v.get('name', '')} {v.get('tagline', '')} {v.get('hubArea', '')} {vibe_txt} {menu_txt}")

    doc_mat = vec.transform(docs)
    q_mat = vec.transform([q])
    sims = cosine_similarity(q_mat, doc_mat)[0]

    ranked = []
    for idx, v in enumerate(venues):
        item = dict(v)
        item["mlMatchScore"] = round(float(sims[idx]), 4)
        ranked.append(item)

    ranked.sort(key=lambda x: x["mlMatchScore"], reverse=True)
    return ranked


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
        if not explicit_grp and pred_grp == "noise" and conf >= 0.50:
            continue

        final_grp = explicit_grp if explicit_grp in ("main", "beverage", "snack", "dessert") else (
            pred_grp if pred_grp != "noise" else "main"
        )
        seen.add(name.lower())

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
    - Image / PDF -> PyMuPDF / Pillow preprocessing -> RapidOCR spatial row pairing -> Ensemble Classifier
    - Text / CSV -> Direct line parsing + Ensemble Classifier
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
    print("Trained DineDynamic Personal ML Ensemble:", json.dumps(meta))
