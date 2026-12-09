import json
import os

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv():
        return False
from flask import Flask, jsonify, render_template, request

from analyzer import (
    SAMPLE_PRODUCTS,
    analyze_food_label,
    build_claude_swap_prompt,
    fetch_openfoodfacts_barcode,
    get_photo_ocr_prompt,
)

load_dotenv()

app = Flask(__name__)


def extract_json_text(raw_text):
    """Strips markdown fences or extra prose around a Claude JSON block."""
    text = (raw_text or "").strip()
    if "```" in text:
        lines = text.splitlines()
        cleaned = []
        in_block = False
        for line in lines:
            if line.strip().startswith("```"):
                in_block = not in_block
                continue
            if in_block:
                cleaned.append(line)
        if cleaned:
            text = "\n".join(cleaned).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def call_claude_api(prompt):
    """Optional API Mode if ANTHROPIC_API_KEY is set in .env."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set in .env. Use Free Mode ($0) with claude.ai instead.")

    try:
        import anthropic
    except ImportError:
        raise ValueError("Install 'anthropic' package or use Free Mode ($0).")

    client = anthropic.Anthropic(api_key=api_key)
    model_id = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip()
    msg = client.messages.create(
        model=model_id,
        max_tokens=1600,
        messages=[{"role": "user", "content": prompt}],
    )
    return json.loads(extract_json_text(msg.content[0].text))


@app.route("/")
def index():
    presets = [{"id": k, "name": v["name"]} for k, v in SAMPLE_PRODUCTS.items()]
    return render_template(
        "index.html",
        presets=presets,
        photo_ocr_prompt=get_photo_ocr_prompt(),
    )


@app.route("/api/preset/<preset_id>")
def api_preset(preset_id):
    if preset_id not in SAMPLE_PRODUCTS:
        return jsonify({"error": "Preset not found."}), 404
    return jsonify(SAMPLE_PRODUCTS[preset_id])


@app.route("/api/barcode", methods=["POST"])
def api_barcode():
    payload = request.get_json(silent=True) or {}
    barcode = payload.get("barcode", "").strip()
    try:
        product = fetch_openfoodfacts_barcode(barcode)
        return jsonify(product)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except Exception as err:
        return jsonify({"error": f"Open Food Facts lookup failed: {str(err)}"}), 502


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    """Instant deterministic audit + generates grounded Claude swap prompt."""
    payload = request.get_json(silent=True) or {}
    try:
        audit = analyze_food_label(payload)
        audit["claude_prompt"] = build_claude_swap_prompt(audit)
        return jsonify(audit)
    except Exception as err:
        return jsonify({"error": f"Could not analyze label: {str(err)}"}), 400


@app.route("/api/import-photo-json", methods=["POST"])
def api_import_photo_json():
    """Parses JSON extracted from a packet photo via free claude.ai and audits it immediately."""
    payload = request.get_json(silent=True) or {}
    raw_text = payload.get("raw_text", "").strip()
    if not raw_text:
        return jsonify({"error": "Paste the JSON extracted by claude.ai first."}), 400
    try:
        product = json.loads(extract_json_text(raw_text))
        audit = analyze_food_label(product)
        audit["claude_prompt"] = build_claude_swap_prompt(audit)
        return jsonify({"product": product, "audit": audit})
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid JSON. Copy Claude's full JSON block and try again."}), 400


@app.route("/api/parse-swaps", methods=["POST"])
def api_parse_swaps():
    """Free Mode ($0): parses Claude's JSON swap advice pasted back from claude.ai."""
    payload = request.get_json(silent=True) or {}
    raw_text = payload.get("raw_text", "").strip()
    if not raw_text:
        return jsonify({"error": "Paste Claude's JSON reply first."}), 400
    try:
        return jsonify(json.loads(extract_json_text(raw_text)))
    except json.JSONDecodeError:
        return jsonify({"error": "Could not parse JSON. Make sure you copied Claude's complete reply."}), 400


@app.route("/api/claude-swaps", methods=["POST"])
def api_claude_swaps():
    """Optional API Mode for one-click Claude swap recommendations."""
    payload = request.get_json(silent=True) or {}
    prompt = payload.get("prompt", "").strip()
    if not prompt:
        return jsonify({"error": "Audit a food label first."}), 400
    try:
        return jsonify(call_claude_api(prompt))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except json.JSONDecodeError:
        return jsonify({"error": "Claude returned malformed JSON. Try again."}), 500
    except Exception as err:
        return jsonify({"error": f"API error: {str(err)}"}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5003)
