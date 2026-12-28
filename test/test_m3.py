import argparse
import csv
import json
import os
import re
import time
from datetime import datetime
import requests

BASE_URL = "https://koikoi-pond.onrender.com"
LOGIN_URL = f"{BASE_URL}/admin/login/"
UPLOAD_URL = f"{BASE_URL}/api/sensors/upload/"
DATA_URL = os.getenv("KOI_DATA_URL", f"{BASE_URL}/api/sensors/data/")
DEVICE_KEY = os.getenv("KOI_DEVICE_KEY", "")

JSON_HEADERS = {"Content-Type": "application/json"}
UPLOAD_HEADERS = {"Content-Type": "application/json"}
if DEVICE_KEY:
    UPLOAD_HEADERS["X-Device-Key"] = DEVICE_KEY

session = requests.Session()


def login_if_needed():
    user = os.getenv("KOI_USER", "")
    pw = os.getenv("KOI_PASS", "")
    if not user or not pw:
        return False
    r = session.get(LOGIN_URL, timeout=25)
    m = re.search(r'name=["\']csrfmiddlewaretoken["\'] value=["\']([^"\']+)["\']', r.text)
    token = m.group(1) if m else ""
    resp = session.post(
        LOGIN_URL,
        data={"username": user, "password": pw, "csrfmiddlewaretoken": token, "next": "/admin/"},
        headers={"Referer": LOGIN_URL},
        timeout=25,
    )
    return resp.status_code in (200, 302)


def fetch_rows():
    try:
        r = session.get(DATA_URL, headers={"X-Requested-With": "XMLHttpRequest"}, timeout=25)
        ctype = (r.headers.get("content-type") or "").lower()
        if r.status_code != 200 or "application/json" not in ctype:
            return [], f"non_json:{r.status_code}:{ctype}"
        data = r.json()
        rows = data if isinstance(data, list) else data.get("results", [])
        return rows, "ok"
    except Exception as e:
        return [], f"err:{e}"


def export_csv(rows, path):
    fields = ["id", "device_id", "temperature", "ph", "tds", "turbidity", "timestamp", "message"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def run_step(step_name, cases):
    before, before_src = fetch_rows()
    export_csv(before, f"test/m3_{step_name}_before.csv")
    logs = []
    for name, method, payload, raw in cases:
        t0 = time.perf_counter()
        if method == "GET":
            r = session.get(UPLOAD_URL, timeout=25)
        elif raw is not None:
            r = session.post(UPLOAD_URL, data=raw, headers=UPLOAD_HEADERS, timeout=25)
        else:
            r = session.post(UPLOAD_URL, json=payload, headers=UPLOAD_HEADERS, timeout=25)
        logs.append({
            "case": name,
            "method": method,
            "status": r.status_code,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "body": r.text[:300],
        })
    after, after_src = fetch_rows()
    export_csv(after, f"test/m3_{step_name}_after.csv")
    out = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "step": step_name,
        "device_key_sent": bool(DEVICE_KEY),
        "before_source": before_src,
        "after_source": after_src,
        "count_before": len(before),
        "count_after": len(after),
        "delta": len(after) - len(before),
        "logs": logs,
    }
    out_path = f"test/m3_{step_name}_results.json"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


STEPS = {
    "step1": [
        ("UT-M3-01_POST_OK", "POST", {"device_id": "KOI_POND_01", "temperature": 24.5, "ph": 7.2, "tds": 240.0, "turbidity": 12.0}, None),
        ("UT-M3-01_GET_405", "GET", None, None),
    ],
    "step2": [
        ("UT-M3-02_BAD_JSON", "POST", None, "{bad_json"),
        ("UT-M3-02_BAD_TYPE", "POST", {"device_id": "KOI_POND_01", "temperature": 24.0, "ph": "abc", "tds": 200, "turbidity": 10}, None),
        ("UT-M3-02_MISSING", "POST", {"device_id": "KOI_POND_01", "temperature": 24.0, "turbidity": 10}, None),
    ],
    "at003": [
        ("AT-003_ALERT_1", "POST", {"device_id": "KOI_POND_01", "temperature": 25.0, "ph": 4.5, "tds": 220.0, "turbidity": 150.0}, None),
        ("AT-003_ALERT_2", "POST", {"device_id": "KOI_POND_01", "temperature": 25.0, "ph": 4.5, "tds": 220.0, "turbidity": 150.0}, None),
    ],
}

if __name__ == "__main__":
    login_if_needed()
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=[*STEPS.keys(), "all"])
    args = parser.parse_args()
    targets = STEPS.keys() if args.step == "all" else [args.step]
    for k in targets:
        run_step(k, STEPS[k])
        if k != list(targets)[-1]:
            time.sleep(2)