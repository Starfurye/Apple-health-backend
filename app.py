"""Apple Health Backend — Flask API
两表设计：HealthRecord（一次上传一条）→ HealthDataPoint（每条数据一条）
"""
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///health.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

# ── Models ──

class HealthRecord(db.Model):
    __tablename__ = "health_records"

    id = db.Column(db.Integer, primary_key=True)
    received_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    # 反向关联：record.data_points
    data_points = db.relationship("HealthDataPoint", backref="record", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "received_at": self.received_at.isoformat(),
            "data_points": [dp.to_dict() for dp in self.data_points],
        }


class HealthDataPoint(db.Model):
    __tablename__ = "health_data_points"

    id = db.Column(db.Integer, primary_key=True)
    record_id = db.Column(db.Integer, db.ForeignKey("health_records.id"), nullable=False)
    type = db.Column(db.String(64), nullable=False)
    date = db.Column(db.DateTime, nullable=False)
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(32), nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "date": self.date.isoformat(),
            "value": self.value,
            "unit": self.unit,
        }


# ── Routes ──

@app.route("/health", methods=["POST"])
def receive_health():
    """接收 iPhone 快捷指令 POST 的 Health 数据。
    一次请求 → 一条 HealthRecord → 多条 HealthDataPoint
    """
    body = request.get_json(silent=True)
    if not body or "data" not in body:
        return jsonify({"status": "error", "message": "Missing 'data' field"}), 400

    # 创建上传记录
    record = HealthRecord()
    db.session.add(record)

    count = 0
    for item in body["data"]:
        try:
            dp = HealthDataPoint(
                record=record,
                type=item["type"],
                date=datetime.fromisoformat(item["date"].replace("Z", "+00:00")),
                value=float(item["value"]),
                unit=item.get("unit", ""),
            )
            db.session.add(dp)
            count += 1
        except (KeyError, ValueError) as e:
            db.session.rollback()
            return jsonify({"status": "error", "message": f"Invalid entry: {e}"}), 400

    db.session.commit()
    return jsonify({
        "status": "ok",
        "record_id": record.id,
        "count": count,
    }), 201


@app.route("/health", methods=["GET"])
def list_health():
    """列出所有 Health 数据（可按 type 筛选，按 record_id 分组）"""
    type_filter = request.args.get("type")
    limit = request.args.get("limit", 200, type=int)

    query = HealthDataPoint.query
    if type_filter:
        query = query.filter_by(type=type_filter)

    points = query.order_by(HealthDataPoint.date.desc()).limit(limit).all()

    return jsonify({
        "count": len(points),
        "data": [dp.to_dict() for dp in points],
    })


@app.route("/health", methods=["DELETE"])
def delete_health():
    """删除 Health 数据，支持按 type / since / until / record_id 筛选。
    示例: DELETE /health?type=Steps
          DELETE /health?since=2020-01-01&until=2020-12-31
          DELETE /health?record_id=1
    """
    type_filter = request.args.get("type")
    since = request.args.get("since")
    until = request.args.get("until")
    record_id = request.args.get("record_id", type=int)

    query = HealthDataPoint.query

    if type_filter:
        query = query.filter_by(type=type_filter)
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
            query = query.filter(HealthDataPoint.date >= since_dt)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'since' date format"}), 400
    if until:
        try:
            until_dt = datetime.fromisoformat(until.replace("Z", "+00:00"))
            query = query.filter(HealthDataPoint.date <= until_dt)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'until' date format"}), 400
    if record_id:
        query = query.filter_by(record_id=record_id)

    points = query.all()
    deleted = len(points)
    affected_records = set()

    for dp in points:
        affected_records.add(dp.record_id)
        db.session.delete(dp)

    # 清理空 record
    for rid in affected_records:
        remaining = HealthDataPoint.query.filter_by(record_id=rid).count()
        if remaining == 0:
            db.session.delete(HealthRecord.query.get(rid))

    db.session.commit()
    return jsonify({
        "status": "ok",
        "deleted_points": deleted,
        "cleaned_records": len(affected_records),
    })


@app.route("/health/records", methods=["GET"])
def list_records():
    """列出所有上传记录（含每条记录下的数据点）"""
    limit = request.args.get("limit", 50, type=int)
    records = HealthRecord.query.order_by(HealthRecord.received_at.desc()).limit(limit).all()

    return jsonify({
        "count": len(records),
        "records": [r.to_dict() for r in records],
    })


# ── Init ──

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=10514, debug=False)
