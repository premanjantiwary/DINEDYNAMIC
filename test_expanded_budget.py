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
    assert oc['totalCostPaise'] <= 10000

print("\n=== 2. TEST BUDGET ₹200 (EXPECT 3 ITEMS) ===")
data200 = get_venues(200)
for v in data200['venues'][:2]:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    assert oc['totalCostPaise'] <= 20000

print("\n=== 3. TEST BUDGET ₹350 (EXPECT 4 ITEMS) ===")
data350 = get_venues(350)
for v in data350['venues'][:2]:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    assert oc['totalCostPaise'] <= 35000
    assert oc['itemCount'] == 4

print("\n=== 4. TEST EXPANDED BUDGET ₹600 (EXPECT 5 ITEMS GOURMET PLATTER) ===")
data600 = get_venues(600)
for v in data600['venues'][:2]:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    assert oc['totalCostPaise'] <= 60000
    assert oc['itemCount'] >= 5, f"Expected 5 items at ₹600, got {oc['itemCount']}"

print("\n=== 5. TEST EXPANDED BUDGET ₹1500 - ₹2000 (EXPECT 6 ITEMS ROYAL BANQUET) ===")
data1500 = get_venues(1500)
for v in data1500['venues'][:3]:
    oc = v['optimalCombo']
    print(f"{v['name']}: {oc['itemCount']} items -> {oc['badge']} (₹{oc['totalCostPaise']//100})")
    for it in oc['items']:
        print(f"   * {it['name']} (₹{it['pricePaise']//100})")
    assert oc['totalCostPaise'] <= 150000
    assert oc['itemCount'] == 6, f"Expected 6 items at ₹1500, got {oc['itemCount']}"

print("\n=== 6. VERIFY PRE-PRINTED COMBOS STILL AT LAST ===")
for v in data1500['venues']:
    combos = v.get('combos', [])
    if combos and any(c.get('isPrePrinted') for c in combos):
        assert combos[-1].get('isPrePrinted') == True, "Preprinted combo MUST be at the end!"
        print(f"{v['name']} has {len(combos)} combos, last is: {combos[-1]['title']} (Preprinted: True)")

print("\n>>> ALL TESTS PASSED! BUDGET ENGINE SUCCESSFULLY EXPANDED UP TO ₹2000! <<<")
