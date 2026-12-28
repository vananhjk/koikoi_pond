import json
import time
from m3_common import (
    TEST_DIR,
    export_readings_csv,
    init_isolated_db,
    simulate_upload_api,
    utc_now_iso,
    write_results_json,
)

UT_ID = "UT_M3_04"


def main() -> None:
    db_path = init_isolated_db(UT_ID, seed_device=True)
    before_csv = TEST_DIR / "ut_m3_04_before.csv"
    after_csv = TEST_DIR / "ut_m3_04_after.csv"

    count_before = export_readings_csv(db_path, before_csv)

    # 1. Gửi bản ghi trước khi ngắt AP
    pre_body = json.dumps({
        "device_id": "KOI_POND_01",
        "temperature": 25.0,
        "ph": 7.3,
        "tds": 210,
        "turbidity": 12.0,
    })
    pre_res = simulate_upload_api(db_path, "POST", {"X-Device-Key": "VALID_KEY_KOI_01"}, pre_body)

    # 2. Thay bằng số đo thật từ Serial Monitor khi tắt/bật AP (đơn vị: giây)
    t_drop_s = 0.0
    t_reconn_s = 4.5
    mttr_s = round(t_reconn_s - t_drop_s, 3)
    wdt_reset_detected = False

    # 3. Gửi bản ghi đầu tiên sau khi AP bật lại
    post_body = json.dumps({
        "device_id": "KOI_POND_01",
        "temperature": 25.1,
        "ph": 7.2,
        "tds": 212,
        "turbidity": 12.5,
    })
    post_res = simulate_upload_api(db_path, "POST", {"X-Device-Key": "VALID_KEY_KOI_01"}, post_body)
    time.sleep(0.05)

    count_after = export_readings_csv(db_path, after_csv)
    passed = (
        pre_res["status"] in (200, 201)
        and post_res["status"] in (200, 201)
        and not wdt_reset_detected
        and (count_after - count_before) == 2
    )

    report = {
        "ut_id": UT_ID,
        "timestamp_utc": utc_now_iso(),
        "db_path": str(db_path),
        "t_drop_s": t_drop_s,
        "t_reconn_s": t_reconn_s,
        "mttr_s": mttr_s,
        "wdt_reset_detected": wdt_reset_detected,
        "pre_status": pre_res["status"],
        "post_status": post_res["status"],
        "count_before": count_before,
        "count_after": count_after,
        "overall_passed": passed,
    }
    out_json = write_results_json(UT_ID, report)
    print(f"[{UT_ID}] overall_passed={passed}, MTTR={mttr_s}s -> {out_json}")


if __name__ == "__main__":
    main()