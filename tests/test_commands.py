"""命令层测试：不联网、不起 AstrBot，用假的 TsnClient 喂命令。

覆盖参数解析、用学号密码加账号、账号增删改查。
跑法：python tests/test_commands.py
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

try:
    from astrbot_plugin_tsn_run import main as plugin_main  # noqa: E402
    from astrbot_plugin_tsn_run.store import AccountStore  # noqa: E402
except ImportError:
    import main as plugin_main  # type: ignore
    from store import AccountStore  # type: ignore

TsnRunPlugin = plugin_main.TsnRunPlugin


class FakeEvent:
    def __init__(self, text: str):
        self.message_str = text
        self.unified_msg_origin = "test:FriendMessage:10001"
        self.session_id = "test-session"

    def plain_result(self, text: str) -> str:
        return text


class FakeContext:
    async def send_message(self, umo, chain):
        return None


class FakeClient:
    """假客户端：密码对就登录成功；跑步接口默认报 403（模拟被禁跑）。"""

    summary_ok = False

    def __init__(self, *args, **kwargs):
        self.token = ""

    async def login_with_password(self, username, password):
        if password != "correct-password":
            raise RuntimeError("用户名或密码错误")
        return {"access_token": "fake-access", "refresh_token": "fake-refresh", "expires_in": 86399}

    async def refresh_token(self, refresh):
        raise RuntimeError("Invalid refresh token")

    def set_token(self, token):
        self.token = token

    async def get_login_user_info(self):
        return {"basUserId": "1001", "studentId": "20250001",
                "userName": "20230001", "nickName": "测试同学"}

    async def sum_exercise_record(self):
        if not self.summary_ok:
            raise RuntimeError("接口返回 403：学校端限制了这个账号的跑步功能（多半在黑名单里）")
        return {"sunRun": {"isShow": "1", "succeed": 0}, "morningRun": {"isShow": "0"},
                "freedomRun": {"isShow": "0"}}

    async def close(self):
        return None


async def run(plugin, text: str) -> list:
    name = text.split()[0].lstrip("/")
    method = {
        "trhelp": plugin.trhelp, "tradd": plugin.tradd, "trlist": plugin.trlist,
        "trset": plugin.trset, "trdel": plugin.trdel, "trstat": plugin.trstat,
        "trnow": plugin.trnow,
    }[name]
    return [item async for item in method(FakeEvent(text))]


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"  {'✅' if ok else '❌'} {name}{('  ' + detail) if detail else ''}")
    return ok


async def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    plugin = TsnRunPlugin(context=FakeContext(), config={})
    plugin.data_dir = tmp
    plugin.store = AccountStore(tmp)
    plugin._refresh_settings()

    passed = []

    text = "\n".join(await run(plugin, "/trhelp"))
    passed.append(check("/trhelp 提到学校", "西南民族大学" in text))
    passed.append(check("/trhelp 用法是学号密码", "<学号> <密码>" in text))
    passed.append(check("/trhelp 没有 trschool", "trschool" not in text))

    out = "\n".join(await run(plugin, "/tradd"))
    passed.append(check("/tradd 缺参数给用法", "用法" in out and "密码" in out))

    out = "\n".join(await run(plugin, "/tradd me 20230001"))
    passed.append(check("/tradd 少一个参数也拦", "用法" in out))

    with patch.object(plugin_main, "TsnClient", FakeClient):
        out = "\n".join(await run(plugin, "/tradd me 20230001 wrong-password"))
        passed.append(check("/tradd 密码错不添加", "用户名或密码错误" in out and plugin.store.get("me") is None))

        out = "\n".join(await run(plugin, "/tradd me 20230001 correct-password"))
        acc = plugin.store.get("me")
        passed.append(check("/tradd 加号成功", acc is not None and "已添加" in out))
        passed.append(check("/tradd 存了密码", bool(acc) and acc.get("password") == "correct-password"))
        passed.append(check("/tradd 存了 token", bool(acc) and acc.get("refresh_token") == "fake-refresh"))
        passed.append(check("/tradd 跑步接口 403 也照样加成功", acc is not None))

    out = "\n".join(await run(plugin, "/trlist"))
    passed.append(check("/trlist 列出账号", "me" in out and "西南民族大学" in out))

    out = "\n".join(await run(plugin, "/trset me km=2.5 type=freedom time=07:15"))
    acc = plugin.store.get("me")
    passed.append(check("/trset 生效", acc["run_km"] == 2.5 and acc["run_type"] == "freedom"
                        and acc["schedule_time"] == "07:15"))

    out = "\n".join(await run(plugin, "/trset me type=swim"))
    passed.append(check("/trset 拒绝非法 type", "morning" in out))

    out = "\n".join(await run(plugin, "/trset nobody km=3"))
    passed.append(check("/trset 未知账号报错", "未找到" in out))

    out = "\n".join(await run(plugin, "/trdel me"))
    passed.append(check("/trdel 删除", plugin.store.get("me") is None and "已删除" in out))

    print()
    if all(passed):
        print(f"✅ 命令层测试全部通过（{len(passed)} 项）")
    else:
        raise SystemExit(f"❌ {passed.count(False)} 项失败")


if __name__ == "__main__":
    asyncio.run(main())
