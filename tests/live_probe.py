"""真实接口联调：用学号 + 密码打体适能接口。

跑法：python tests/live_probe.py <学号> <密码>
或用环境变量 TSN_USER / TSN_PWD。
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
from tsn_mod.sdk import TsnClient, TsnError  # noqa: E402
from tsn_mod.service import TsnService  # noqa: E402


async def main() -> None:
    username = sys.argv[1] if len(sys.argv) > 1 else os.getenv("TSN_USER", "")
    password = sys.argv[2] if len(sys.argv) > 2 else os.getenv("TSN_PWD", "")
    if not username or not password:
        raise SystemExit("用法：python tests/live_probe.py <学号> <密码>")

    profile = swun.profile()
    print("学校:", profile["school_name"], profile["cloud_url"])

    client = TsnClient(school_code=profile["school_code"], cloud_url=profile["cloud_url"],
                       open_id=profile["open_id"], device_id=uuid.uuid4().hex, verify_ssl=False)

    print("\n--- 1) 学号密码登录 ---")
    try:
        tokens = await client.login_with_password(username, password)
        print(f"  ✅ access_token={tokens['access_token'][:16]}...  "
              f"refresh_token={str(tokens.get('refresh_token'))[:16]}...")
        client.set_token(tokens["access_token"])
    except TsnError as exc:
        print(f"  ❌ {exc.code} {exc.message}")
        await client.close()
        return

    print("\n--- 2) 用户信息 ---")
    try:
        info = await client.get_login_user_info()
        print(f"  ✅ {info.get('userName')} / {info.get('nickName')}")
    except Exception as exc:
        print("  ❌", exc)

    print("\n--- 3) 跑步项目 ---")
    try:
        summary = await client.sum_exercise_record()
        for key, value in summary.items():
            if isinstance(value, dict):
                print(f"  {key}: isShow={value.get('isShow')} succeed={value.get('succeed')}")
    except TsnError as exc:
        print(f"  ❌ {exc.code} {exc.message}")

    print("\n--- 4) 阳光跑参数 ---")
    try:
        st = await client.get_exercise_setting(1, swun.CAMPUS_LON, swun.CAMPUS_LAT)
        print(f"  ✅ totalRange={st.get('totalRange')} step={st.get('step')} "
              f"时长窗={st.get('startQualifiedTime')}-{st.get('endQualifiedTime')} 分钟")
    except TsnError as exc:
        print(f"  ❌ {exc.code} {exc.message}")
    await client.close()

    print("\n--- 5) service 层：refresh 失效时能否用密码自动重登 ---")
    settings = {"run_type": "sun", "run_km": 2.0, "simulate_wait": False,
                "max_wait_seconds": 5, "path_shape": "oval", "path_radius_m": 130,
                "device": {}, "request": {"timeout": 20, "verify_ssl": False}}
    service = TsnService(settings, ROOT / "data")
    account = {"name": "probe", **profile, "device_id": uuid.uuid4().hex,
               "refresh_token": "invalid-token-for-test", "username": username,
               "password": password, "run_type": "sun", "run_km": 2.0,
               "campus_lon": swun.CAMPUS_LON, "campus_lat": swun.CAMPUS_LAT}
    try:
        c2 = await service.client_for(account)
        info = await c2.get_login_user_info()
        print(f"  ✅ 故意给错 refresh_token 也能自动重登：{info.get('userName')}")
        await c2.close()
    except Exception as exc:
        print(f"  ❌ {exc}")


if __name__ == "__main__":
    asyncio.run(main())
