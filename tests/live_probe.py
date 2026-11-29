"""真实接口联调（需要西南民族大学的 refresh_token）。

跑法：python tests/live_probe.py [refresh_token]
不传参数时读环境变量 TSN_REFRESH。
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tsn_mod import swun  # noqa: E402
from tsn_mod.service import TsnService  # noqa: E402


async def main() -> None:
    refresh = sys.argv[1] if len(sys.argv) > 1 else os.getenv("TSN_REFRESH", "")
    if not refresh:
        raise SystemExit("缺少 refresh_token")

    profile = swun.profile()
    print("学校:", profile["school_name"], profile["cloud_url"])

    settings = {
        "run_type": "sun", "run_km": 2.0, "simulate_wait": False,
        "max_wait_seconds": 60, "path_shape": "oval", "path_radius_m": 130,
        "device": {}, "request": {"timeout": 20, "verify_ssl": False},
    }
    service = TsnService(settings, ROOT / "data")
    account = {
        "name": "probe", **profile,
        "device_id": uuid.uuid4().hex,
        "refresh_token": refresh,
        "run_type": "sun", "run_km": 2.0,
        "campus_lon": swun.CAMPUS_LON, "campus_lat": swun.CAMPUS_LAT,
    }

    print("\n--- 统计 ---")
    try:
        stats = await service.stats(account)
        for key, value in stats.items():
            print(f"  {value['label']}: 开放={value['open']} 有效={value['success']} 里程={value['range']}")
    except Exception as exc:
        print("  统计失败:", exc)

    print("\n--- 执行一次 ---")
    try:
        result = await service.execute(account, trigger="probe")
        print("  成功:", {k: result[k] for k in ("run_type_label", "distance_km", "duration_s", "steps", "points")})
        print("  判定:", result.get("verdict"))
    except Exception as exc:
        print(f"  抛出（预期错误路径）: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
