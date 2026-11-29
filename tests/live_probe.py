"""真实接口联调（需要有效的 refresh_token）。

跑法：python tests/live_probe.py [school_code] [refresh_token]
不传参数时读环境变量 TSN_REFRESH / TSN_SCHOOL。
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tsn_mod.school import find_school  # noqa: E402
from tsn_mod.service import TsnService  # noqa: E402


async def main() -> None:
    school_code = sys.argv[1] if len(sys.argv) > 1 else os.getenv("TSN_SCHOOL", "swun")
    refresh = sys.argv[2] if len(sys.argv) > 2 else os.getenv("TSN_REFRESH", "")
    if not refresh:
        raise SystemExit("缺少 refresh_token")

    profile = await find_school(school_code)
    print("学校档案:", profile)

    settings = {
        "run_type": "sun", "run_km": 2.0, "simulate_wait": False,
        "max_wait_seconds": 60, "path_shape": "oval", "path_radius_m": 130,
        "device": {}, "request": {"timeout": 20, "verify_ssl": False},
    }
    service = TsnService(settings, ROOT / "data")
    account = {
        "name": "probe", "school_code": profile["school_code"],
        "school_name": profile["school_name"], "cloud_url": profile["cloud_url"],
        "open_id": profile["open_id"], "device_id": uuid.uuid4().hex,
        "refresh_token": refresh, "run_type": "sun", "run_km": 2.0,
    }

    print("\n--- 统计 ---")
    try:
        stats = await service.stats(account)
        for key, value in stats.items():
            print(f"  {value['label']}: 开放={value['open']} 有效={value['success']} 里程={value['range']}")
    except Exception as exc:
        import traceback

        print("  统计失败:", exc)
        traceback.print_exc()

    print("\n--- 执行一次 ---")
    try:
        result = await service.execute(account, trigger="probe")
        print("  成功:", {k: result[k] for k in ("run_type_label", "distance_km", "duration_s", "steps", "points")})
        print("  判定:", result.get("verdict"))
    except Exception as exc:
        print(f"  抛出（这是预期的错误路径）: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
