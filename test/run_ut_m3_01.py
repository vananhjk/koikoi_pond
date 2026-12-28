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

UT_ID = "UT_M3_01"


def main() -> None:
    db_path = init_isolated_db(UT_ID, seed_device=True)
    before_csv = TEST_DIR / "ut_m3_01_before.csv"
    after_csv = TEST_DIR / "ut_m3_01_after.csv"

    count_before = export_readings_csv(db_path, before_csv)
    valid_body = json.dumps({
        "device_id": "KOI_POND_01",
        "temperature": 24.5,
        "ph": 7.2,
        "tds": 220,
        "turbidity": 15.0,
    })

    cases = [
        ("step1_valid_post", "POST", {"X-Device-Key": "VALID_KEY_KOI_01"}, valid_body, {200, 201}),
        ("step2_get_rejected", "GET", {"X-Device-Key": "VALID_KEY_KOI_01"}, "", {405}),
        ("step3a_missing_key", "POST", {}, valid_body, {401, 403}),
        ("step3b_empty_key", "POST", {"X-Device-Key": "   "}, valid_body, {401, 403}),
        ("step3c_wrong_key", "POST", {"X-Device-Key": "WRONG_KEY"}, valid_body, {401, 403}),
        (
            "step4_mismatch_device",
            "POST",
            {"X-Device-Key": "VALID_KEY_KOI_01"},
            json.dumps({
                "device_id": "UNKNOWN_DEV",
                "temperature": 24.5,
                "ph": 7.2,
                "tds": 220,
                "turbidity": 15.0,
            }),
            {401, 403, 404},
        ),
    ]

    results = []
    for name, method, headers, body, expected_codes in cases:
        res = simulate_upload_api(db_path, method, headers, body)
        passed = res["status"] in expected_codes
        results.append({
            "case": name,
            "method": method,
            "expected_status": sorted(expected_codes),
            "actual_status": res["status"],
            "passed": passed,
            "response": res["body"],
        })

    count_after = export_readings_csv(db_path, after_csv)
    # Chỉ step1 được phép tăng đúng 1 bản ghi
    db_delta_ok = (count_after - count_before) == 1

    report = {
        "ut_id": UT_ID,
        "timestamp_utc": utc_now_iso(),
        "db_path": str(db_path),
        "count_before": count_before,
        "count_after": count_after,
        "db_delta_ok": db_delta_ok,
        "overall_passed": all(r["passed"] for r in results) and db_delta_ok,
        "cases": results,
    }
    out_json = write_results_json(UT_ID, report)
    print(f"[{UT_ID}] overall_passed={report['overall_passed']} -> {out_json}")


if __name__ == "__main__":
    main()