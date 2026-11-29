"""端到端验证：本地模拟服务端 + 插件完整跑步流程。

跑法（插件根目录）：python tests/e2e_mock.py
验证点：
  1. refresh_token 换 access_token
  2. 签名 + AES/RSA 加密的请求能被服务端解出来
  3. getSetting 的密文能正确解密
  4. 轨迹/步数/时长按合格线生成，isValid=1
  5. addExerciseRecord 提交后能查到记录且判定合格
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mock_server import MockServer  # noqa: E402
from tsn_mod.service import TsnService  # noqa: E402


async def main() -> None:
    server = MockServer().start()
    print("mock server:", server.base_url)
    settings = {
        "run_type": "sun",
        "run_km": 2.0,
        "simulate_wait": False,
        "max_wait_seconds": 5,
        "path_shape": "oval",
        "path_radius_m": 130,
        "device": {},
        "request": {"timeout": 10, "verify_ssl": False},
    }
    service = TsnService(settings, ROOT / "data" / "e2e")
    account = {
        "name": "e2e",
        "school_code": "mock",
        "cloud_url": server.base_url,
        "open_id": "mock-open-id",
        "device_id": "mock-device",
        "refresh_token": "mock-refresh",
        "run_type": "sun",
        "run_km": 2.0,
    }
    try:
        stats = await service.stats(account)
        print("统计:", {k: (v["open"], v["success"]) for k, v in stats.items()})
        result = await service.execute(account, trigger="e2e")
        print("执行结果:")
        for key in ("run_type_label", "distance_km", "duration_s", "steps", "points", "path_source", "record_id"):
            print(f"  {key}: {result[key]}")
        print("  判定:", result.get("verdict"))
        print("  资格:", result.get("qualification"))
        assert result["success"] and result["verdict"]["sportStatus"] == "1", "端到端未通过"
        assert result["qualification"]["isValid"] == 1

        from mock_server import RECORDS

        risk = RECORDS["MOCK-REC"]["risk_fields"]
        print("\n风控字段校验（模拟服务端解出来的）:")
        for key, value in risk.items():
            print(f"  {key}: {value}")
        if RECORDS["MOCK-REC"]["problems"]:
            raise AssertionError(f"风控字段缺失: {RECORDS['MOCK-REC']['problems']}")
        print("\n✅ 端到端验证通过：签名/加密/风控字段/轨迹/提交/判定全部正确")
    finally:
        server.stop()


if __name__ == "__main__":
    asyncio.run(main())
