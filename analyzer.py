"""
HexaScan Deterministic Nutrition & Ingredient Analysis Engine.
Pure procedural Python (no OOP classes) so every threshold, unit conversion,
and risk rule is transparent and easy to defend line-by-line.

Important: This tool performs nutrition-label screening based on WHO / ICMR-NIN /
FSSAI public nutrient reference thresholds. It is NOT medical advice and does not
predict individual physiological blood-glucose (mg/dL) or blood-pressure (mmHg) shifts.
"""
import re
import requests

# Daily Reference Limits (Adult baseline: WHO & ICMR-NIN guidelines)
DAILY_LIMITS = {
    "sugar_g": 25.0,       # WHO conditional / ICMR-NIN free sugar guideline (~25g/day)
    "sodium_mg": 2000.0,   # WHO adult sodium cap (2000 mg/day ≈ 5g salt)
    "sat_fat_g": 22.0,     # ~10% of a 2000 kcal diet
    "total_fat_g": 65.0,
    "fiber_g": 30.0,       # Recommended daily fiber intake
}

# Front-of-Pack Red Hexagon Thresholds (per 100g for solids, per 100ml for liquids)
# Modeled after strict HFSS / front-of-pack warning benchmarks (FSSAI / PAHO-aligned)
HEXAGON_THRESHOLDS = {
    "solid": {
        "sugar_g": 15.0,      # >= 15g sugar per 100g -> HIGH SUGAR
        "sodium_mg": 500.0,   # >= 500mg sodium per 100g -> HIGH SALT
        "sat_fat_g": 5.0,     # >= 5g saturated fat per 100g -> HIGH SAT. FAT
        "total_fat_g": 17.5,  # >= 17.5g total fat per 100g -> HIGH FAT
    },
    "liquid": {
        "sugar_g": 7.5,       # >= 7.5g sugar per 100ml -> HIGH SUGAR
        "sodium_mg": 250.0,   # >= 250mg sodium per 100ml -> HIGH SALT
        "sat_fat_g": 2.5,     # >= 2.5g sat fat per 100ml -> HIGH SAT. FAT
        "total_fat_g": 8.75,
    },
}

# Hidden ingredient & additive decoder dictionaries
HIDDEN_SUGARS = {
    "maltodextrin": "High-glycemic starch derivative that spikes glucose rapidly even when 'sugar' looks low.",
    "liquid glucose": "Concentrated glucose syrup used as a cheap sweetener and humectant.",
    "glucose syrup": "Refined liquid sugar with a very high glycemic index.",
    "invert sugar": "Chemically split sucrose (glucose + fructose) that absorbs rapidly.",
    "invert syrup": "Liquid sucrose blend that disguises added sugar under a technical name.",
    "dextrose": "Pure glucose derived from corn or wheat starch.",
    "high fructose corn syrup": "Industrial fructose-glucose syrup linked to rapid glycemic and hepatic load.",
    "corn syrup": "Refined starch-derived sugar syrup.",
    "maltose": "Disaccharide malt sugar with a very high glycemic index.",
    "fructose": "Concentrated fruit sugar; metabolized primarily in the liver.",
    "sucrose": "Chemical name for refined table sugar.",
    "jaggery": "Unrefined cane sugar; still counts toward daily free-sugar load.",
    "caramel": "Often burnt sugar coloring (INS 150) or caramelized sugar.",
    "malt extract": "Malted barley sugar syrup commonly used in biscuits and malt drinks.",
    "barley malt": "Malted grain sugar source that raises glycemic load.",
    "fruit juice concentrate": "Stripped of intact fiber; acts like free sugar in the body.",
    "honey": "Natural sweetener, but still behaves as free sugar on glycemic load.",
    "dextrin": "Partially hydrolyzed starch that breaks down quickly into glucose.",
}

HIDDEN_SODIUM = {
    "ins 621": "Monosodium Glutamate (MSG) — umami flavor enhancer that adds hidden sodium.",
    "e621": "Monosodium Glutamate (MSG) — umami flavor enhancer that adds hidden sodium.",
    "monosodium glutamate": "MSG — flavor enhancer contributing to overall sodium load.",
    "ins 627": "Disodium Guanylate — ultra-processed savory enhancer paired with MSG.",
    "ins 631": "Disodium Inosinate — ultra-processed savory enhancer paired with MSG.",
    "ins 635": "Disodium 5'-Ribonucleotides — intense savory flavor enhancer (marker of ultra-processing).",
    "ins 211": "Sodium Benzoate — chemical preservative adding sodium.",
    "sodium benzoate": "Chemical preservative contributing to sodium load.",
    "ins 500": "Sodium Carbonates / Baking Soda — leavening agent that contributes sodium.",
    "sodium bicarbonate": "Baking soda — adds sodium even in sweet baked goods like biscuits.",
    "sodium chloride": "Chemical name for common table salt.",
    "yeast extract": "Savory flavor booster that often carries high hidden sodium and free glutamates.",
    "hydrolyzed vegetable protein": "Ultra-processed savory booster rich in sodium and glutamates.",
    "soy sauce": "Fermented seasoning with very high sodium concentration.",
    "black salt": "Kala namak — still predominantly sodium chloride.",
    "rock salt": "Sendha namak — still ~97-98% sodium chloride; counts fully toward BP sodium limits.",
}

FAT_AND_REFINED_FLAGS = {
    "palm oil": "Refined palm oil (~50% saturated fat); cheap industrial frying/baking fat.",
    "palmolein": "Liquid fraction of palm oil high in palmitic saturated fat.",
    "hydrogenated vegetable oil": "Trans-fat / high-saturated-fat industrial shortening.",
    "partially hydrogenated": "Source of artificial trans fats linked to cardiovascular risk.",
    "vanaspati": "Hydrogenated vegetable fat high in saturated and potential trans fats.",
    "interesterified": "Chemically modified industrial fat used as a shortening substitute.",
    "refined wheat flour": "Maida — stripped of bran and fiber, causing faster glucose absorption.",
    "maida": "Refined wheat flour stripped of fiber; raises glycemic load quickly.",
    "wheat flour (refined)": "Refined flour with low intact fiber.",
}

ADDITIVE_DECODER = {
    "ins 322": ("Lecithin (Emulsifier)", "low", "Common soy/sunflower emulsifier used for texture; generally benign."),
    "ins 471": ("Mono- & Diglycerides (Emulsifier)", "moderate", "Industrial emulsifier marker of ultra-processed food (NOVA 4)."),
    "ins 472": ("Esters of Mono/Diglycerides", "moderate", "Synthetic dough conditioner and emulsifier."),
    "ins 412": ("Guar Gum (Thickener)", "low", "Plant-derived soluble fiber thickener."),
    "ins 415": ("Xanthan Gum (Thickener)", "low", "Fermented polysaccharide stabilizer."),
    "ins 319": ("TBHQ (Antioxidant)", "high", "Synthetic petroleum-derived preservative used in fried snacks to prevent oil rancidity."),
    "tbhq": ("TBHQ / INS 319 (Antioxidant)", "high", "Synthetic preservative common in shelf-stable fried snacks."),
    "ins 320": ("BHA (Antioxidant)", "high", "Synthetic antioxidant preservative with regulatory caution in several countries."),
    "ins 150d": ("Sulfite Ammonia Caramel", "moderate", "Class IV caramel color used in colas, malt drinks, and sauces."),
    "ins 150c": ("Ammonia Caramel", "moderate", "Industrial brown coloring agent."),
    "ins 102": ("Tartrazine (Yellow Dye)", "high", "Artificial azo food coloring linked to sensitivity in some children."),
    "ins 110": ("Sunset Yellow (Dye)", "high", "Artificial azo food dye."),
    "ins 129": ("Allura Red (Dye)", "high", "Artificial food dye."),
    "ins 950": ("Acesulfame Potassium", "moderate", "Artificial non-nutritive sweetener."),
    "ins 951": ("Aspartame", "moderate", "Artificial sweetener."),
    "ins 955": ("Sucralose", "moderate", "Artificial zero-calorie sweetener."),
    "ins 551": ("Silicon Dioxide", "low", "Anti-caking agent in spice/seasoning sachets."),
    "ins 330": ("Citric Acid", "low", "Standard acidity regulator."),
    "ins 451": ("Triphosphates", "moderate", "Phosphate stabilizer/humectant used in instant noodles and processed meats."),
    "ins 501": ("Potassium Carbonates", "low", "Acidity regulator / noodle dough firming agent."),
    "ins 503": ("Ammonium Carbonates", "low", "Leavening agent used in biscuits and crackers."),
    "artificial flavour": ("Artificial Flavoring", "moderate", "Lab-synthesized flavor compounds (NOVA 4 ultra-processed indicator)."),
    "nature identical": ("Nature-Identical Flavoring", "moderate", "Chemically synthesized compounds mimicking natural aromas (NOVA 4 indicator)."),
}

# Realistic built-in sample products for instant offline/live demos
SAMPLE_PRODUCTS = {
    "instant_noodles": {
        "id": "instant_noodles",
        "name": "Masala Instant Noodles (70g Pack)",
        "category": "solid",
        "serving_size": 70.0,
        "calories_100g": 427.0,
        "carbs_100g": 63.5,
        "sugar_100g": 2.4,
        "fiber_100g": 3.6,
        "protein_100g": 8.0,
        "total_fat_100g": 15.7,
        "sat_fat_100g": 7.4,
        "sodium_mg_100g": 1228.0,
        "ingredients": (
            "Refined wheat flour (Maida), Palm oil, Iodized salt, Wheat gluten, "
            "Thickeners (INS 508, INS 412), Acidity regulators (INS 501, INS 500), "
            "Humectant (INS 451). Tastemaker: Mixed spices, Hydrolyzed vegetable protein, "
            "Sugar, Noodle powder, Flavor enhancers (INS 627, INS 631), Yeast extract, "
            "Anticaking agent (INS 551), Caramel color (INS 150d)."
        ),
    },
    "digestive_biscuits": {
        "id": "digestive_biscuits",
        "name": "'Healthy' Whole-Wheat Digestive Biscuits",
        "category": "solid",
        "serving_size": 30.0,
        "calories_100g": 482.0,
        "carbs_100g": 68.0,
        "sugar_100g": 17.8,
        "fiber_100g": 5.5,
        "protein_100g": 7.2,
        "total_fat_100g": 20.4,
        "sat_fat_100g": 9.8,
        "sodium_mg_100g": 420.0,
        "ingredients": (
            "Whole wheat flour (55%), Refined palm oil, Sugar, Refined wheat flour (Maida), "
            "Invert sugar syrup, Malt extract, Raising agents (INS 500, INS 503), "
            "Iodized salt, Emulsifiers (INS 322, INS 471), Nature identical flavoring."
        ),
    },
    "malt_drink": {
        "id": "malt_drink",
        "name": "Chocolate Malt Health Drink Powder",
        "category": "solid",
        "serving_size": 25.0,
        "calories_100g": 392.0,
        "carbs_100g": 85.0,
        "sugar_100g": 36.5,
        "fiber_100g": 2.2,
        "protein_100g": 7.5,
        "total_fat_100g": 2.1,
        "sat_fat_100g": 1.1,
        "sodium_mg_100g": 240.0,
        "ingredients": (
            "Cereal extract (Barley malt, Wheat), Sugar, Maltodextrin, Cocoa solids, "
            "Liquid glucose, Milk solids, Minerals, Caramel color (INS 150c), "
            "Acidity regulator (INS 501), Salt, Artificial flavour, Vitamins."
        ),
    },
    "masala_chips": {
        "id": "masala_chips",
        "name": "Spicy Masala Potato Chips (50g Bag)",
        "category": "solid",
        "serving_size": 50.0,
        "calories_100g": 544.0,
        "carbs_100g": 53.0,
        "sugar_100g": 3.5,
        "fiber_100g": 4.2,
        "protein_100g": 6.8,
        "total_fat_100g": 33.8,
        "sat_fat_100g": 14.5,
        "sodium_mg_100g": 760.0,
        "ingredients": (
            "Potatoes, Edible vegetable oil (Palmolein), Seasoning (Spices, Iodized salt, "
            "Black salt, Sugar, Dextrose, Maltodextrin, Flavor enhancers INS 621, INS 627, "
            "INS 631, Citric acid INS 330, Antioxidant TBHQ INS 319)."
        ),
    },
    "roasted_makhana": {
        "id": "roasted_makhana",
        "name": "Lightly Salted Roasted Makhana (Fox Nuts)",
        "category": "solid",
        "serving_size": 30.0,
        "calories_100g": 365.0,
        "carbs_100g": 74.0,
        "sugar_100g": 0.5,
        "fiber_100g": 11.5,
        "protein_100g": 9.8,
        "total_fat_100g": 3.2,
        "sat_fat_100g": 0.7,
        "sodium_mg_100g": 210.0,
        "ingredients": "Popped lotus seeds (Makhana 94%), Cold-pressed olive oil, Pink salt, Black pepper.",
    },
}


def safe_float(value, default=0.0):
    """Safely converts incoming form/API values into non-negative floats."""
    if value is None or value == "":
        return default
    try:
        num = float(str(value).strip())
        return max(0.0, num)
    except (ValueError, TypeError):
        return default


def scan_ingredients(ingredients_text):
    """
    Deterministic regex/substring scanner that flags:
    - Hidden sugars
    - Hidden sodium sources
    - Refined flour & industrial fats
    - INS / E-number additives
    """
    raw = (ingredients_text or "").strip()
    lower = raw.lower()
    # Normalize "INS 621" vs "INS621" vs "E 621" vs "E621"
    normalized = re.sub(r"\bins\s*[-:]?\s*(\d+[a-z]?)\b", r"ins \1", lower)
    normalized = re.sub(r"\be\s*[-:]?\s*(\d{3}[a-z]?)\b", r"ins \1", normalized)

    hidden_sugars = []
    hidden_sodium = []
    fat_refined_flags = []
    additives = []

    for term, reason in HIDDEN_SUGARS.items():
        if re.search(rf"\b{re.escape(term)}\b", normalized):
            hidden_sugars.append({"name": term.title(), "reason": reason})

    for term, reason in HIDDEN_SODIUM.items():
        if re.search(rf"\b{re.escape(term)}\b", normalized):
            hidden_sodium.append({"name": term.upper() if term.startswith("ins ") else term.title(), "reason": reason})

    for term, reason in FAT_AND_REFINED_FLAGS.items():
        if term in normalized:
            fat_refined_flags.append({"name": term.title(), "reason": reason})

    seen_additives = set()
    for code, (label, risk, desc) in ADDITIVE_DECODER.items():
        if code in normalized and label not in seen_additives:
            seen_additives.add(label)
            additives.append({"code": code.upper(), "name": label, "risk": risk, "desc": desc})

    # Detect any uncataloged INS codes so nothing slips past the scanner
    for match in re.findall(r"\bins\s+\d{3}[a-z]?\b", normalized):
        if match not in ADDITIVE_DECODER and match not in HIDDEN_SODIUM:
            upper_code = match.upper()
            if upper_code not in seen_additives:
                seen_additives.add(upper_code)
                additives.append({
                    "code": upper_code,
                    "name": f"Food Additive ({upper_code})",
                    "risk": "moderate",
                    "desc": "Industrial food additive code (INS/E-number); marker of processed formulation.",
                })

    # Estimate NOVA processing tier deterministically
    ultra_markers = (
        len([a for a in additives if a["risk"] in {"moderate", "high"}])
        + len([s for s in hidden_sugars if s["name"].lower() in {"maltodextrin", "liquid glucose", "invert sugar", "invert syrup", "dextrose", "high fructose corn syrup"}])
        + len([n for n in hidden_sodium if "ins " in n["name"].lower() or "hydrolyzed" in n["name"].lower()])
        + len([f for f in fat_refined_flags if "hydrogenated" in f["name"].lower() or "interesterified" in f["name"].lower()])
    )
    if ultra_markers >= 2:
        nova_group = 4
        nova_label = "NOVA 4 — Ultra-Processed Food (Industrial formulation with cosmetic additives/extracts)"
    elif ultra_markers == 1 or len(fat_refined_flags) >= 1 or len(hidden_sugars) >= 1:
        nova_group = 3
        nova_label = "NOVA 3 — Processed Food (Added oils, sugars, or refined starches)"
    else:
        nova_group = 1
        nova_label = "NOVA 1/2 — Minimally Processed (Whole ingredients with basic culinary seasoning)"

    return {
        "hidden_sugars": hidden_sugars,
        "hidden_sodium": hidden_sodium,
        "fat_refined_flags": fat_refined_flags,
        "additives": additives,
        "nova_group": nova_group,
        "nova_label": nova_label,
    }


def analyze_food_label(product):
    """
    Main deterministic nutrition auditor.
    Computes per-serving loads, % of WHO/ICMR-NIN daily limits, Red Hexagon warnings,
    Glycemic Spike Risk tier, Sodium/BP Load tier, and Non-Diagnostic Suitability Matrix.
    """
    name = (product.get("name") or "Packaged Food Item").strip()
    category = product.get("category", "solid")
    if category not in {"solid", "liquid"}:
        category = "solid"
    unit = "ml" if category == "liquid" else "g"

    serving_size = safe_float(product.get("serving_size"), 50.0)
    if serving_size <= 0:
        serving_size = 50.0

    # Per 100g / 100ml nutrients
    cal_100 = safe_float(product.get("calories_100g"), 0.0)
    carbs_100 = safe_float(product.get("carbs_100g"), 0.0)
    sugar_100 = safe_float(product.get("sugar_100g"), 0.0)
    fiber_100 = safe_float(product.get("fiber_100g"), 0.0)
    protein_100 = safe_float(product.get("protein_100g"), 0.0)
    fat_100 = safe_float(product.get("total_fat_100g"), 0.0)
    sat_fat_100 = safe_float(product.get("sat_fat_100g"), 0.0)
    sodium_100 = safe_float(product.get("sodium_mg_100g"), 0.0)

    # Scale to actual serving size
    ratio = serving_size / 100.0
    per_serving = {
        "calories": round(cal_100 * ratio, 1),
        "carbs_g": round(carbs_100 * ratio, 1),
        "sugar_g": round(sugar_100 * ratio, 1),
        "fiber_g": round(fiber_100 * ratio, 1),
        "protein_g": round(protein_100 * ratio, 1),
        "total_fat_g": round(fat_100 * ratio, 1),
        "sat_fat_g": round(sat_fat_100 * ratio, 1),
        "sodium_mg": round(sodium_100 * ratio, 1),
    }

    # % of Adult Daily Limit per serving
    daily_pct = {
        "sugar": round((per_serving["sugar_g"] / DAILY_LIMITS["sugar_g"]) * 100.0, 1),
        "sodium": round((per_serving["sodium_mg"] / DAILY_LIMITS["sodium_mg"]) * 100.0, 1),
        "sat_fat": round((per_serving["sat_fat_g"] / DAILY_LIMITS["sat_fat_g"]) * 100.0, 1),
        "total_fat": round((per_serving["total_fat_g"] / DAILY_LIMITS["total_fat_g"]) * 100.0, 1),
    }

    # Scan ingredients
    ing_scan = scan_ingredients(product.get("ingredients", ""))

    # 1. Front-of-Pack Red Hexagon Warning Badges (per 100g/100ml benchmarks)
    limits = HEXAGON_THRESHOLDS[category]
    hexagons = []
    if sugar_100 >= limits["sugar_g"]:
        hexagons.append({
            "id": "HIGH_SUGAR",
            "title": "HIGH IN",
            "nutrient": "SUGAR",
            "detail": f"{sugar_100:.1f}g per 100{unit} (threshold: {limits['sugar_g']}g)",
        })
    if sodium_100 >= limits["sodium_mg"]:
        hexagons.append({
            "id": "HIGH_SALT",
            "title": "HIGH IN",
            "nutrient": "SALT",
            "detail": f"{sodium_100:.0f}mg sodium per 100{unit} (threshold: {limits['sodium_mg']:.0f}mg)",
        })
    if sat_fat_100 >= limits["sat_fat_g"]:
        hexagons.append({
            "id": "HIGH_SAT_FAT",
            "title": "HIGH IN",
            "nutrient": "SAT. FAT",
            "detail": f"{sat_fat_100:.1f}g per 100{unit} (threshold: {limits['sat_fat_g']}g)",
        })
    if fat_100 >= limits["total_fat_g"]:
        hexagons.append({
            "id": "HIGH_FAT",
            "title": "HIGH IN",
            "nutrient": "TOTAL FAT",
            "detail": f"{fat_100:.1f}g per 100{unit} (threshold: {limits['total_fat_g']}g)",
        })

    # 2. Glycemic Spike Risk Tier (Deterministic proxy — NOT a medical BG prediction)
    net_carbs_serv = max(0.0, per_serving["carbs_g"] - per_serving["fiber_g"])
    carb_to_fiber = round(carbs_100 / fiber_100, 1) if fiber_100 > 0 else (99.0 if carbs_100 > 0 else 0.0)
    high_gi_terms = {"maltodextrin", "liquid glucose", "glucose syrup", "dextrose", "maltose", "refined wheat flour", "maida"}
    has_fast_starch = any(
        item["name"].lower() in high_gi_terms
        for item in (ing_scan["hidden_sugars"] + ing_scan["fat_refined_flags"])
    )

    glycemic_points = 0
    glycemic_reasons = []
    if per_serving["sugar_g"] >= 10.0 or sugar_100 >= limits["sugar_g"]:
        glycemic_points += 3
        glycemic_reasons.append(f"{per_serving['sugar_g']}g sugar/serving ({daily_pct['sugar']}% of 25g daily cap)")
    elif per_serving["sugar_g"] >= 5.0:
        glycemic_points += 1
        glycemic_reasons.append(f"{per_serving['sugar_g']}g sugar/serving")

    if net_carbs_serv >= 25.0 and carb_to_fiber > 10.0:
        glycemic_points += 2
        glycemic_reasons.append(f"High refined-carb ratio ({carb_to_fiber}:1 carbs-to-fiber, {net_carbs_serv:.1f}g net carbs/serving)")
    elif net_carbs_serv >= 15.0 and carb_to_fiber > 8.0:
        glycemic_points += 1
        glycemic_reasons.append(f"Moderate net carbs ({net_carbs_serv:.1f}g) with low buffering fiber")

    if has_fast_starch:
        glycemic_points += 2
        glycemic_reasons.append("Contains fast-absorbing refined flour or glucose/maltodextrin derivatives")

    if per_serving["fiber_g"] >= 3.0 and per_serving["protein_g"] >= 5.0:
        glycemic_points = max(0, glycemic_points - 1)
        glycemic_reasons.append("Fiber + protein partially buffer digestion speed")

    if glycemic_points >= 4:
        glycemic_tier = "High"
    elif glycemic_points >= 2:
        glycemic_tier = "Moderate"
    else:
        glycemic_tier = "Low"

    # 3. Sodium / BP Load Tier (Deterministic proxy — NOT a medical mmHg prediction)
    bp_reasons = []
    if daily_pct["sodium"] >= 20.0 or sodium_100 >= limits["sodium_mg"]:
        bp_tier = "High"
        bp_reasons.append(f"One serving delivers {per_serving['sodium_mg']:.0f}mg sodium ({daily_pct['sodium']}% of 2,000mg WHO daily cap)")
    elif daily_pct["sodium"] >= 10.0 or sodium_100 >= (limits["sodium_mg"] * 0.6):
        bp_tier = "Moderate"
        bp_reasons.append(f"One serving delivers {per_serving['sodium_mg']:.0f}mg sodium ({daily_pct['sodium']}% of daily limit)")
    else:
        bp_tier = "Low"
        bp_reasons.append(f"Low sodium footprint ({per_serving['sodium_mg']:.0f}mg/serving = {daily_pct['sodium']}% daily cap)")

    if ing_scan["hidden_sodium"]:
        names = ", ".join(x["name"] for x in ing_scan["hidden_sodium"][:3])
        bp_reasons.append(f"Hidden sodium contributors detected: {names}")

    # 4. Overall Clean-Label Score (0..100)
    score = 95
    score -= len(hexagons) * 16
    if ing_scan["nova_group"] == 4:
        score -= 18
    elif ing_scan["nova_group"] == 3:
        score -= 8
    score -= min(12, len(ing_scan["hidden_sugars"]) * 4)
    score -= min(10, len([a for a in ing_scan["additives"] if a["risk"] == "high"]) * 6)
    if fiber_100 >= 6.0:
        score += 6
    if protein_100 >= 8.0:
        score += 4
    clean_score = max(5, min(100, round(score)))

    if clean_score >= 80:
        grade = "A"
    elif clean_score >= 65:
        grade = "B"
    elif clean_score >= 45:
        grade = "C"
    elif clean_score >= 25:
        grade = "D"
    else:
        grade = "F"

    # 5. Non-Diagnostic Suitability Matrix
    suitability = [
        {
            "profile": "Blood-Sugar Watch",
            "status": "Limit / Avoid" if glycemic_tier == "High" else ("Portion Watch" if glycemic_tier == "Moderate" else "Generally Fit"),
            "tone": "danger" if glycemic_tier == "High" else ("warn" if glycemic_tier == "Moderate" else "good"),
            "reason": "; ".join(glycemic_reasons) if glycemic_reasons else "Low sugar and gentle net-carb load per serving.",
        },
        {
            "profile": "BP / Low-Sodium Watch",
            "status": "Limit / Avoid" if bp_tier == "High" else ("Portion Watch" if bp_tier == "Moderate" else "Generally Fit"),
            "tone": "danger" if bp_tier == "High" else ("warn" if bp_tier == "Moderate" else "good"),
            "reason": "; ".join(bp_reasons),
        },
        {
            "profile": "Kids' Daily Tiffin",
            "status": (
                "Occasional Only"
                if (len(hexagons) >= 2 or ing_scan["nova_group"] == 4 or any(a["risk"] == "high" for a in ing_scan["additives"]))
                else ("Portion Watch" if len(hexagons) == 1 else "Generally Fit")
            ),
            "tone": (
                "danger"
                if (len(hexagons) >= 2 or ing_scan["nova_group"] == 4 or any(a["risk"] == "high" for a in ing_scan["additives"]))
                else ("warn" if len(hexagons) == 1 else "good")
            ),
            "reason": (
                f"{len(hexagons)} red-hexagon warning(s) and {ing_scan['nova_label'].split(' — ')[0]}."
                if len(hexagons) > 0 or ing_scan["nova_group"] == 4
                else "No red-hexagon warnings and minimal industrial additives."
            ),
        },
        {
            "profile": "Heart & Everyday Habit",
            "status": "Occasional Treat" if (sat_fat_100 >= limits["sat_fat_g"] or clean_score < 50) else ("Balanced in Moderation" if clean_score < 75 else "Everyday Friendly"),
            "tone": "danger" if (sat_fat_100 >= limits["sat_fat_g"] or clean_score < 50) else ("warn" if clean_score < 75 else "good"),
            "reason": (
                f"Saturated fat is {sat_fat_100:.1f}g/100{unit} ({daily_pct['sat_fat']}% daily cap/serving)."
                if sat_fat_100 >= limits["sat_fat_g"]
                else f"Clean-label score {clean_score}/100 with {per_serving['sat_fat_g']}g saturated fat per serving."
            ),
        },
    ]

    return {
        "name": name,
        "category": category,
        "unit": unit,
        "serving_size": serving_size,
        "per_100": {
            "calories": cal_100,
            "carbs_g": carbs_100,
            "sugar_g": sugar_100,
            "fiber_g": fiber_100,
            "protein_g": protein_100,
            "total_fat_g": fat_100,
            "sat_fat_g": sat_fat_100,
            "sodium_mg": sodium_100,
        },
        "per_serving": per_serving,
        "daily_pct": daily_pct,
        "hexagons": hexagons,
        "glycemic_tier": glycemic_tier,
        "glycemic_reasons": glycemic_reasons or ["Low sugar & balanced carbohydrate profile."],
        "carb_to_fiber": carb_to_fiber,
        "bp_tier": bp_tier,
        "bp_reasons": bp_reasons,
        "clean_score": clean_score,
        "grade": grade,
        "ingredients_raw": (product.get("ingredients") or "").strip(),
        "ingredients_scan": ing_scan,
        "suitability": suitability,
        "disclaimer": (
            "Educational nutrition-label screening based on WHO / ICMR-NIN / FSSAI daily limits. "
            "Individual blood-glucose and blood-pressure responses vary; consult a physician or registered dietitian for medical advice."
        ),
    }


def fetch_openfoodfacts_barcode(barcode):
    """
    Keyless live lookup against Open Food Facts API v2.
    Handles real-world schema quirks: kJ-to-kcal conversion and salt-g to sodium-mg fallback.
    """
    clean_code = re.sub(r"[^0-9]", "", str(barcode or ""))
    if len(clean_code) < 8:
        raise ValueError("Enter a valid numeric barcode (8 to 14 digits, e.g. 8901058851229).")

    url = f"https://world.openfoodfacts.org/api/v2/product/{clean_code}.json"
    headers = {"User-Agent": "HexaScanStudentBuild/1.0 (https://github.com/CaptainGaurav007)"}
    resp = requests.get(url, headers=headers, timeout=12)
    if resp.status_code == 404:
        raise ValueError(f"Barcode {clean_code} was not found in Open Food Facts. Try pasting the label or using Photo-to-JSON mode.")
    resp.raise_for_status()

    data = resp.json()
    if data.get("status") != 1 or not data.get("product"):
        raise ValueError(f"Barcode {clean_code} not found in Open Food Facts. Use manual entry or Photo-to-JSON mode.")

    p = data["product"]
    n = p.get("nutriments") or {}

    # Handle kJ -> kcal fallback cleanly
    kcal = safe_float(n.get("energy-kcal_100g"), 0.0)
    if kcal == 0.0 and n.get("energy-kj_100g"):
        kcal = round(safe_float(n.get("energy-kj_100g")) / 4.184, 1)

    # Handle sodium (g -> mg) or salt (g -> sodium mg = salt_g * 400) fallback
    sodium_mg = 0.0
    if n.get("sodium_100g") is not None:
        sodium_mg = round(safe_float(n.get("sodium_100g")) * 1000.0, 1)
    elif n.get("salt_100g") is not None:
        sodium_mg = round(safe_float(n.get("salt_100g")) * 400.0, 1)

    # Detect liquid vs solid from categories or serving string
    cats = " ".join(p.get("categories_tags") or []).lower()
    serving_str = str(p.get("serving_size") or "")
    is_liquid = any(k in cats for k in ["beverage", "drink", "juice", "soda", "milk"]) or "ml" in serving_str.lower()

    # Parse numeric serving size if available
    serv_match = re.search(r"(\d+(?:\.\d+)?)", serving_str)
    serving_val = float(serv_match.group(1)) if serv_match else (200.0 if is_liquid else 50.0)

    return {
        "name": p.get("product_name") or p.get("generic_name") or f"Product {clean_code}",
        "category": "liquid" if is_liquid else "solid",
        "serving_size": serving_val,
        "calories_100g": kcal,
        "carbs_100g": safe_float(n.get("carbohydrates_100g"), 0.0),
        "sugar_100g": safe_float(n.get("sugars_100g"), 0.0),
        "fiber_100g": safe_float(n.get("fiber_100g"), 0.0),
        "protein_100g": safe_float(n.get("proteins_100g"), 0.0),
        "total_fat_100g": safe_float(n.get("fat_100g"), 0.0),
        "sat_fat_100g": safe_float(n.get("saturated-fat_100g"), 0.0),
        "sodium_mg_100g": sodium_mg,
        "ingredients": p.get("ingredients_text_en") or p.get("ingredients_text") or "",
        "barcode": clean_code,
    }


def build_claude_swap_prompt(audit):
    """Builds a grounded Free Mode ($0) / API prompt for Claude to explain hidden risks & cleaner swaps."""
    hex_list = ", ".join(h["nutrient"] for h in audit["hexagons"]) or "None"
    sugars = ", ".join(x["name"] for x in audit["ingredients_scan"]["hidden_sugars"]) or "None"
    sodiums = ", ".join(x["name"] for x in audit["ingredients_scan"]["hidden_sodium"]) or "None"
    additives = ", ".join(f"{a['code']} ({a['name']})" for a in audit["ingredients_scan"]["additives"]) or "None"

    return f"""You are HexaScan's transparent food-label educator.
Our deterministic Python engine already computed all nutrition metrics and WHO/ICMR-NIN thresholds below.
STRICT SAFETY RULES:
- Do NOT recalculate scores or invent specific blood-glucose (mg/dL) or blood-pressure (mmHg) numerical predictions.
- Keep advice educational, practical, and non-diagnostic.
- Suggest realistic, easy-to-find cleaner swaps (especially whole-food or minimally processed everyday options available in India & globally).

Product: {audit['name']} (Serving: {audit['serving_size']}{audit['unit']})
Clean-Label Score: {audit['clean_score']}/100 (Grade {audit['grade']})
Front-of-Pack Red Hexagon Warnings: {hex_list}
Processing Level: {audit['ingredients_scan']['nova_label']}

Per Serving Metrics:
- Calories: {audit['per_serving']['calories']} kcal
- Sugar: {audit['per_serving']['sugar_g']}g ({audit['daily_pct']['sugar']}% of 25g daily cap)
- Sodium: {audit['per_serving']['sodium_mg']}mg ({audit['daily_pct']['sodium']}% of 2000mg daily cap)
- Saturated Fat: {audit['per_serving']['sat_fat_g']}g ({audit['daily_pct']['sat_fat']}% of 22g daily cap)
- Fiber: {audit['per_serving']['fiber_g']}g | Protein: {audit['per_serving']['protein_g']}g

Deterministic Load Tiers:
- Glycemic Spike Risk: {audit['glycemic_tier']} ({'; '.join(audit['glycemic_reasons'])})
- Sodium / BP Load: {audit['bp_tier']} ({'; '.join(audit['bp_reasons'])})

Hidden Ingredients Detected:
- Hidden Sugars: {sugars}
- Hidden Sodium: {sodiums}
- Additives / Codes: {additives}

Return ONLY valid JSON (no markdown fences, no extra commentary) matching this exact schema:
{{
  "plain_english_verdict": "2-sentence honest summary of what this product actually is behind the front-of-pack marketing.",
  "marketing_vs_reality": "1-2 sentences highlighting the biggest hidden catch on this label.",
  "better_alternatives": [
    {{
      "swap_name": "Concrete everyday cleaner alternative",
      "why_better": "Clear nutritional reason (lower sodium, intact fiber, zero industrial additives).",
      "quick_prep_tip": "How to make it convenient or tasty in under 5 minutes."
    }},
    {{
      "swap_name": "Second practical alternative",
      "why_better": "Why it improves on glycemic or sodium load.",
      "quick_prep_tip": "Practical tip."
    }}
  ],
  "smart_pairing_tip": "If someone still eats this occasionally, 1 practical pairing tip (e.g., adding veggies/protein or splitting the seasoning sachet) to soften the load."
}}
"""


def get_photo_ocr_prompt():
    """Zero-cost vision bridge: users attach a packet photo in free claude.ai and paste this JSON back."""
    return """Look at this food packet's nutrition table and ingredient list photo.
Extract the values per 100g (or per 100ml for drinks) and return ONLY valid JSON matching this exact schema:
{
  "name": "Product name",
  "category": "solid",
  "serving_size": 50,
  "calories_100g": 0,
  "carbs_100g": 0,
  "sugar_100g": 0,
  "fiber_100g": 0,
  "protein_100g": 0,
  "total_fat_100g": 0,
  "sat_fat_100g": 0,
  "sodium_mg_100g": 0,
  "ingredients": "Full ingredient text transcribed exactly as printed"
}
Rules:
- Convert kJ to kcal if needed (kcal = kJ / 4.184).
- Convert salt (g) to sodium (mg) if only salt is listed (sodium_mg = salt_g * 400).
- Use 0 if a nutrient is not printed on the label.
"""
