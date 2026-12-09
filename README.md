# HexaScan — Smart Food Label Auditor & Red-Hexagon Warning Engine

Packaged food labels hide added sugars under technical names (`maltodextrin`, `invert syrup`, `liquid glucose`), bury sodium inside flavor enhancers (`INS 621`, `INS 627`, `INS 631`), and push "healthy" front-of-pack claims on ultra-processed snacks.

**HexaScan** combines a **deterministic Python nutrition engine** with **Claude** (zero-cost `claude.ai` mode + optional Claude API mode):

1. **Auto-Generated Front-of-Pack Red Hexagon Warnings:** Evaluates nutrients per 100g/100ml against strict HFSS benchmarks and renders crisp SVG warning hexagons (`HIGH SUGAR`, `HIGH SALT`, `HIGH SAT. FAT`, `HIGH TOTAL FAT`).
2. **Evidence-Based Glycemic & Sodium/BP Load Tiers (Zero Fake Medical Numbers):** Instead of inventing unverified blood-glucose (mg/dL) or blood-pressure (mmHg) predictions, Python computes exact **% of WHO/ICMR-NIN daily limits** (25g sugar, 2,000mg sodium, 22g sat fat), **carb-to-fiber ratios**, and **refined-starch flags**.
3. **Hidden Ingredient & INS/E-Number Decoder:** Flags disguised sugars, hidden sodium boosters, industrial fats (`palmolein`, `hydrogenated oil`, `TBHQ`), and estimates NOVA processing tier.
4. **3 Zero-Cost Ways to Scan Any Product:**
   - **Built-in Demo Presets** (Masala Instant Noodles, "Healthy" Digestive Biscuits, Chocolate Malt Drink, Masala Chips, Roasted Makhana).
   - **Live Keyless Barcode Lookup** via the **Open Food Facts v2 API** (with automatic `kJ -> kcal` and `salt -> sodium` unit normalization).
   - **Free Photo-to-JSON Bridge:** Drop any back-of-pack photo into free `claude.ai` using the built-in prompt, paste the extracted JSON into HexaScan, and get an instant audit.
5. **Claude Smarter Swap Advisor:** Grounded strictly in the deterministic Python numbers to explain marketing vs. reality and suggest practical, everyday cleaner swaps.

## Quick Start (WSL / Linux / macOS / Windows)

```bash
python3 -m venv .venv
source .venv/bin/activate                  # Windows PowerShell: .\.venv\Scripts\activate
pip install flask requests python-dotenv   # Add `anthropic` only if using API mode
python app.py
```

Open `http://127.0.0.1:5003` in your browser.

## Project Structure

```text
hexascan/
├── app.py               # Procedural Flask server (presets, barcode API, photo JSON import, Claude advisor)
├── analyzer.py          # Pure Python nutrition math, WHO/ICMR-NIN thresholds, hidden-ingredient decoder
├── requirements.txt     # Dependencies
├── .env.example         # Optional ANTHROPIC_API_KEY
├── .gitignore
├── README.md
└── templates/
    └── index.html       # Interactive Red-Hexagon SVG dashboard + suitability matrix + Claude panel
```
