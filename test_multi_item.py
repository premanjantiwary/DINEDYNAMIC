import urllib.request
import json

def get_venues(budget_rupees):
    url = f'http://localhost:5000/api/venues?budget={budget_rupees * 100}'
    with urllib.request.urlopen(url) as resp:
        return json.loads(resp.read().decode('utf-8'))

print("=== 1. TEST BUDGET ₹100 (EXPECT 2 ITEMS) ===")
data100 = get_venues(100)
for v in data100['venues'][:2]:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    for it in oc['items']:
        print(f"   * {it['name']} (₹{it['pricePaise']//100})")
    assert oc['itemCount'] == 2, f"Expected 2 items at ₹100, got {oc['itemCount']}"
    assert oc['totalCostPaise'] <= 10000, "Exceeded budget ₹100"

print("\n=== 2. TEST BUDGET ₹200 (EXPECT 3 ITEMS WHERE AFFORDABLE) ===")
data200 = get_venues(200)
for v in data200['venues']:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    for it in oc['items']:
        print(f"   * {it['name']} (₹{it['pricePaise']//100})")
    assert oc['totalCostPaise'] <= 20000, "Exceeded budget ₹200"
    # If the venue has 3 items that sum to <= 200, it MUST be 3 items
    prices = sorted([m['pricePaise'] for m in v['menu']])
    if sum(prices[:3]) <= 20000:
        assert oc['itemCount'] >= 3, f"Expected at least 3 items for {v['name']} at ₹200, got {oc['itemCount']}"

print("\n=== 3. TEST BUDGET ₹350 (EXPECT 4 ITEMS WHERE 4 CATEGORIES FIT) ===")
data350 = get_venues(350)
for v in data350['venues']:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    for it in oc['items']:
        print(f"   * {it['name']} (₹{it['pricePaise']//100})")
    assert oc['totalCostPaise'] <= 35000, "Exceeded budget ₹350"
    assert oc['itemCount'] == 4, f"Expected 4 items for {v['name']} at ₹350, got {oc['itemCount']}"

print("\n=== 4. TEST COMBOS ORDERING (PRINTED AT LAST) ===")
for v in data350['venues']:
    combos = v['combos']
    if len(combos) > 1:
        last_combo = combos[-1]
        print(f"{v['name']} last combo: {last_combo['title']} (isPrePrinted: {last_combo.get('isPrePrinted')})")
        if any(c.get('isPrePrinted') for c in combos):
            assert last_combo.get('isPrePrinted') == True, "Preprinted combo MUST be at the very end!"

print("\n>>> SUCCESS! ALL INVARIANTS AND MULTI-ITEM SCALING PASSED WITH 100% ACCURACY! <<<")
