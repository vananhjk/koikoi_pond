import json
from m3_common import (
    TEST_DIR,
    export_readings_csv,
    init_isolated_db,
    simulate_upload_api,
    utc_now_iso,
    write_results_json,
)

UT_ID = "UT_M3_02"


def main() -> None:
    db_path = init_isolated_db(UT_ID, seed_device=True)
    before_csv = TEST_DIR / "ut_m3_02_before.csv"
    after_csv = TEST_DIR / "ut_m3_02_after.csv"

    count_before = export_readings_csv(db_path, before_csv)
    headers = {"X-Device-Key": "VALID_KEY_KOI_01"}

    bad_cases = [
        ("step1a_malformed_json", "{bad_json"),
        ("step1b_empty_string", ""),
        ("step1c_json_array", "[]"),
        ("step2_missing_ph", json.dumps({"device_id": "KOI_POND_01", "temperature": 24.5, "tds": 220, "turbidity": 15})),
        ("step3a_str_temp", json.dumps({"device_id": "KOI_POND_01", "temperature": "abc", "ph": 7.2, "tds": 220, "turbidity": 15})),
        ("step3b_null_ph", json.dumps({"device_id": "KOI_POND_01", "temperature": 24.5, "ph": None, "tds": 220, "turbidity": 15})),
        ("step3c_bool_tds", json.dumps({"device_id": "KOI_POND_01", "temperature": 24.5, "ph": 7.2, "tds": True, "turbidity": 15})),
        ("step4a_ph_high", json.dumps({"device_id": "KOI_POND_01", "temperature": 24.5, "ph": 16.0, "tds": 220, "turbidity": 15})),
        ("step4b_tds_neg", json.dumps({"device_id": "KOI_POND_01", "temperature": 24.5, "ph": 7.2, "tds": -10, "turbidity": 15})),
    ]

    results = []
    for name, raw_body in bad_cases:
        res = simulate_upload_api(db_path, "POST", headers, raw_body)
        results.append({
            "case": name,
            "expected_status": 400,
            "actual_status": res["status"],
            "passed": res["status"] == 400,
            "response": res["body"],
        })

    count_after = export_readings_csv(db_path, after_csv)
    no_dirty_rows = count_before == count_after

    report = {
        "ut_id": UT_ID,
        "timestamp_utc": utc_now_iso(),
        "db_path": str(db_path),
        "count_before": count_before,
        "count_after": count_after,
        "no_dirty_rows": no_dirty_rows,
        "overall_passed": all(r["passed"] for r in results) and no_dirty_rows,
        "cases": results,
    }
    out_json = write_results_json(UT_ID, report)
    print(f"[{UT_ID}] overall_passed={report['overall_passed']} -> {out_json}")


if __name__ == "__main__":
    main()