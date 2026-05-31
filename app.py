"""Apple Health Backend — Flask API"""
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///health.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# ── Model ──

class HealthEntry(db.Model):
    __tablename__ = "health_entries"

    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(64), nullable=False)
    date = db.Column(db.DateTime, nullable=False)
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(32), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "date": self.date.isoformat(),
            "value": self.value,
            "unit": self.unit,
            "created_at": self.created_at.isoformat(),
        }

# ── Routes ──

@app.route("/health", methods=["POST"])
def receive_health():
    """Receive Apple Health data from iOS Shortcuts."""
    body = request.get_json(silent=True)
    if not body or "data" not in body:
        return jsonify({"status": "error", "message": "Missing 'data' field"}), 400

    count = 0
    for item in body["data"]:
        try:
            entry = HealthEntry(
                type=item["type"],
                date=datetime.fromisoformat(item["date"].replace("Z", "+00:00")),
                value=float(item["value"]),
                unit=item["unit"],
            )
            db.session.add(entry)
            count += 1
        except (KeyError, ValueError) as e:
            return jsonify({"status": "error", "message": f"Invalid entry: {e}"}), 400

    db.session.commit()
    return jsonify({"status": "ok", "count": count}), 201

@app.route("/health", methods=["GET"])
def list_health():
    """List all health entries (newest first)."""
    type_filter = request.args.get("type")
    limit = request.args.get("limit", 100, type=int)

    query = HealthEntry.query
    if type_filter:
        query = query.filter_by(type=type_filter)
    entries = query.order_by(HealthEntry.date.desc()).limit(limit).all()

    return jsonify({"count": len(entries), "data": [e.to_dict() for e in entries]})

# ── Init ──

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=10514, debug=False)
