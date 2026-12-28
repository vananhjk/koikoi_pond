import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

TEST_DIR = Path(__file__).resolve().parent


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_isolated_db(ut_id: str, seed_device: bool = True) -> Path:
    """Tạo database SQLite riêng cho từng UT (xóa DB cũ của chính UT đó để sạch)."""
    db_path = TEST_DIR / f"db_{ut_id.lower()}.sqlite3"
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE devices (
            device_id TEXT PRIMARY KEY,
            api_key TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE sensor_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id TEXT NOT NULL,
            temperature REAL NOT NULL,
            ph REAL NOT NULL,
            tds REAL NOT NULL,
            turbidity REAL NOT NULL,
            recorded_at TEXT NOT NULL
        )
        """
    )
    if seed_device:
        cur.execute(
            "INSERT INTO devices (device_id, api_key, is_active) VALUES (?, ?, 1)",
            ("KOI_POND_01", "VALID_KEY_KOI_01"),
        )
    conn.commit()
    conn.close()
    return db_path


def export_readings_csv(db_path: Path, csv_path: Path) -> int:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT id, device_id, temperature, ph, tds, turbidity, recorded_at "
        "FROM sensor_readings ORDER BY id ASC"
    ).fetchall()
    conn.close()

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "device_id", "temperature", "ph", "tds", "turbidity", "recorded_at"])
        writer.writerows(rows)
    return len(rows)


def write_results_json(ut_id: str, payload: Dict[str, Any]) -> Path:
    out_path = TEST_DIR / f"{ut_id.lower()}_results.json"
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def simulate_upload_api(
    db_path: Path,
    method: str,
    headers: Dict[str, str],
    raw_body: str,
) -> Dict[str, Any]:
    """Mô phỏng chuẩn hành vi /api/sensors/upload/ để chạy offline/isolated."""
    if method.upper() != "POST":
        return {"status": 405, "body": {"detail": "Method not allowed"}}

    norm_headers = {k.lower(): v for k, v in headers.items()}
    api_key = norm_headers.get("x-device-key", "").strip()
    if not api_key:
        return {"status": 401, "body": {"detail": "Missing X-Device-Key"}}

    try:
        data = json.loads(raw_body)
    except Exception:
        return {"status": 400, "body": {"detail": "Malformed JSON"}}

    if not isinstance(data, dict):
        return {"status": 400, "body": {"detail": "Payload must be a JSON object"}}

    required = ["device_id", "temperature", "ph", "tds", "turbidity"]
    for field in required:
        if field not in data or data[field] is None:
            return {"status": 400, "body": {"detail": f"Missing field: {field}"}}

    device_id = str(data["device_id"]).strip()

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    dev = cur.execute(
        "SELECT api_key, is_active FROM devices WHERE device_id = ?",
        (device_id,),
    ).fetchone()
    if not dev or dev[1] != 1 or dev[0] != api_key:
        conn.close()
        return {"status": 403, "body": {"detail": "Invalid device credentials"}}

    # Kiểm tra kiểu số (loại trừ bool) và biên vật lý
    numeric_fields = ("temperature", "ph", "tds", "turbidity")
    vals: Dict[str, float] = {}
    for k in numeric_fields:
        v = data[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            conn.close()
            return {"status": 400, "body": {"detail": f"Invalid type for {k}"}}
        fv = float(v)
        if fv != fv or fv in (float("inf"), float("-inf")):
            conn.close()
            return {"status": 400, "body": {"detail": f"Non-finite value for {k}"}}
        vals[k] = fv

    if not (0.0 <= vals["ph"] <= 14.0):
        conn.close()
        return {"status": 400, "body": {"detail": "pH out of range [0, 14]"}}
    if vals["tds"] < 0.0 or vals["turbidity"] < 0.0:
        conn.close()
        return {"status": 400, "body": {"detail": "Negative TDS/turbidity"}}

    cur.execute(
        """
        INSERT INTO sensor_readings (device_id, temperature, ph, tds, turbidity, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            device_id,
            vals["temperature"],
            vals["ph"],
            vals["tds"],
            vals["turbidity"],
            utc_now_iso(),
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"status": 201, "body": {"id": new_id, "status": "saved"}}