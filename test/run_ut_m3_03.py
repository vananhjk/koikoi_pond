import json
from pathlib import Path
from m3_common import (
    TEST_DIR,
    export_readings_csv,
    init_isolated_db,
    simulate_upload_api,
    utc_now_iso,
    write_results_json,
)

UT_ID = "UT_M3_03"
HAS_PERSISTENT_STORAGE_V1_0 = False  # Đổi True nếu firmware v1.1 có SD/NVS/LittleFS


def main() -> None:
    db_path = init_isolated_db(UT_ID, seed_device=True)
    queue_file = TEST_DIR / "outbox_ut_m3_03.json"
    before_csv = TEST_DIR / "ut_m3_03_before.csv"
    after_csv = TEST_DIR / "ut_m3_03_after.csv"

    count_before = export_readings_csv(db_path, before_csv)

    samples = [
        {"seq": 1, "device_id": "KOI_POND_01", "temperature": 24.5, "ph": 7.2, "tds": 220, "turbidity": 15.0},
        {"seq": 2, "device_id": "KOI_POND_01", "temperature": 24.6, "ph": 6.1, "tds": 235, "turbidity": 18.0},
        {"seq": 3, "device_id": "KOI_POND_01", "temperature": 24.7, "ph": 7.1, "tds": 225, "turbidity": 14.0},
    ]

    if not HAS_PERSISTENT_STORAGE_V1_0:
        queue_file.write_text(json.dumps({"queued": samples, "persisted_after_reboot": False}, indent=2))
        count_after = export_readings_csv(db_path, after_csv)
        report = {
            "ut_id": UT_ID,
            "timestamp_utc": utc_now_iso(),
            "status": "N/A",
            "reason": "Hardware v1.0 has no SD card / NVS / LittleFS persistent outbox",
            "db_path": str(db_path),
            "count_before": count_before,
            "count_after": count_after,
        }
        out_json = write_results_json(UT_ID, report)
        print(f"[{UT_ID}] N/A (v1.0) -> {out_json}")
        return

    # Nhánh v1.1: giả lập enqueue -> reboot -> flush theo FIFO
    queue_file.write_text(json.dumps(samples, indent=2))
    loaded = json.loads(queue_file.read_text())
    synced = 0
    for item in loaded:
        body = json.dumps({k: v for k, v in item.items() if k != "seq"})
        res = simulate_upload_api(db_path, "POST", {"X-Device-Key": "VALID_KEY_KOI_01"}, body)
        if res["status"] in (200, 201):
            synced += 1
    queue_file.write_text("[]")
    count_after = export_readings_csv(db_path, after_csv)
    report = {
        "ut_id": UT_ID,
        "timestamp_utc": utc_now_iso(),
        "status": "PASS" if synced == len(samples) and (count_after - count_before) == len(samples) else "FAIL",
        "synced": synced,
        "count_before": count_before,
        "count_after": count_after,
    }
    out_json = write_results_json(UT_ID, report)
    print(f"[{UT_ID}] -> {out_json}")


if __name__ == "__main__":
    main()