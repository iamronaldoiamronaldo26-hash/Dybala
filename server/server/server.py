from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import os, json, time, secrets, hashlib
from datetime import datetime

app = Flask(__name__, static_folder="static")
CORS(app)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["60 per minute"],
    storage_uri="memory://"
)

DATA_FILE = "status_data.json"

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            return json.load(f)
    return {}

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/api/register", methods=["POST"])
@limiter.limit("5 per minute")
def register():
    """Called by tracker to register and get a link code"""
    secret = request.json.get("secret")
    if not secret:
        return jsonify({"error": "Missing secret"}), 400

    data = load_data()
    
    # Generate a link code
    link_code = secrets.token_hex(3).upper()  # e.g. A3F9B2
    hashed_secret = hashlib.sha256(secret.encode()).hexdigest()

    data[link_code] = {
        "secret_hash": hashed_secret,
        "status": "offline",
        "last_seen": None,
        "channels": 0,
        "webhooks": 0,
        "giveaways_today": 0,
        "last_check": None,
        "ping": None,
        "registered_at": datetime.utcnow().isoformat()
    }
    save_data(data)
    return jsonify({"link_code": link_code})


@app.route("/api/update", methods=["POST"])
@limiter.limit("30 per minute")
def update():
    """Called by tracker every poll to update status"""
    payload = request.json
    link_code = payload.get("link_code", "").upper()
    secret = payload.get("secret", "")

    data = load_data()
    if link_code not in data:
        return jsonify({"error": "Invalid link code"}), 404

    hashed = hashlib.sha256(secret.encode()).hexdigest()
    if hashed != data[link_code]["secret_hash"]:
        return jsonify({"error": "Unauthorized"}), 401

    data[link_code].update({
        "status": "online",
        "last_seen": datetime.utcnow().isoformat(),
        "channels": payload.get("channels", 0),
        "webhooks": payload.get("webhooks", 0),
        "giveaways_today": payload.get("giveaways_today", 0),
        "last_check": payload.get("last_check"),
        "ping": payload.get("ping"),
    })
    save_data(data)
    return jsonify({"ok": True})


@app.route("/api/status/<link_code>", methods=["GET"])
@limiter.limit("30 per minute")
def get_status(link_code):
    """Public endpoint — friends call this to see status"""
    data = load_data()
    link_code = link_code.upper()

    if link_code not in data:
        return jsonify({"error": "Invalid link code"}), 404

    entry = data[link_code]

    # Mark offline if no update in 5 minutes
    if entry.get("last_seen"):
        last = datetime.fromisoformat(entry["last_seen"])
        if (datetime.utcnow() - last).seconds > 300:
            entry["status"] = "offline"

    # Don't expose secret hash
    safe = {k: v for k, v in entry.items() if k != "secret_hash"}
    return jsonify(safe)


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve(path):
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
