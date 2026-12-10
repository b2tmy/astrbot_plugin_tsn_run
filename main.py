"""AstrBot 插件：西南民族大学 体适能校园跑每日自动打卡。

只服务这一所学校，学校入口和 openId 写死在 tsn_mod/swun.py，换学校要自己改。

命令一览（管理员命令会校验权限）：
  /trhelp                     查看全部命令
  /tradd <别名> <学号> <密码>   添加账号（用体适能账号密码自动换 token）
  /trlist                     列出账号与最近结果
  /trnow <别名|all>           立刻跑一次（后台执行，完成后再通知）
  /trstat <别名|all>          查询有效次数与里程
  /trset <别名> km=2.5 type=sun time=06:30 enable=false
  /trtoken <别名> <refresh_token>  手动塞一个 token（一般用不着）
  /trdel <别名>               删除账号
  /trbind /trunbind           绑定/解绑自动结果通知会话
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.star import Context, Star, register

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:  # AstrBot 以包形式加载
    from .common import cfg_get, mask, parse_kv, resolve_data_dir, rest_args
    from .store import AccountStore
    from .tsn_mod import swun
    from .tsn_mod.scheduler import RunScheduler
    from .tsn_mod.sdk import TsnClient
    from .tsn_mod.service import RUN_TYPE_LABEL, TsnService
except ImportError:  # 直接 python main.py 时
    from common import cfg_get, mask, parse_kv, resolve_data_dir, rest_args  # type: ignore
    from store import AccountStore  # type: ignore
    from tsn_mod import swun  # type: ignore
    from tsn_mod.scheduler import RunScheduler  # type: ignore
    from tsn_mod.sdk import TsnClient  # type: ignore
    from tsn_mod.service import RUN_TYPE_LABEL, TsnService  # type: ignore

PLUGIN_NAME = "astrbot_plugin_tsn_run"
AUTHOR = "yg"
DESC = "西南民族大学 体适能校园跑自动打卡"

HELP_TEXT = f"""【{swun.SCHOOL_NAME} 体适能自动跑】
/tradd <别名> <学号> <密码>        添加账号
   · 密码是**体适能账号**的密码，不是统一认证的密码
   · 没设过就去这里点「忘记密码」设一个：{swun.H5_LOGIN_URL}
   · 插件会自己换 token，失效了用密码重登，不用你管
/trlist                          账号列表
/trnow <别名|all>                立即跑一次
/trstat <别名|all>               查询有效次数
/trset <别名> km=2.5 type=sun time=06:30 enable=false
/trtoken <别名> <refresh_token>  手动塞 token（一般用不着）
/trdel <别名>                    删除账号
/trbind /trunbind                绑定自动结果通知
说明：默认每天按 time 自动跑一次，失败按配置间隔重试；只跑学校开放中的项目。
本插件只写死了 {swun.SCHOOL_NAME}（{swun.SCHOOL_CODE}），换学校要自己改 tsn_mod/swun.py。"""


@register(PLUGIN_NAME, AUTHOR, DESC, "1.0.0")
class TsnRunPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.data_dir = resolve_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = AccountStore(self.data_dir)
        self.settings: Dict[str, Any] = {}
        self.service: TsnService | None = None
        self.scheduler: RunScheduler | None = None

    # ------------------------------------------------------------ 生命周期
    def _settings(self) -> Dict[str, Any]:
        return {
            "scheduler_enabled": bool(cfg_get(self.config, "scheduler_enabled", True)),
            "poll_interval_seconds": int(cfg_get(self.config, "poll_interval_seconds", 60)),
            "initial_time": str(cfg_get(self.config, "initial_time", "06:30")),
            "random_offset_minutes": int(cfg_get(self.config, "random_offset_minutes", 10)),
            "retry_interval_minutes": int(cfg_get(self.config, "retry_interval_minutes", 10)),
            "retry_count": int(cfg_get(self.config, "retry_count", 3)),
            "fallback_times_csv": str(cfg_get(self.config, "fallback_times_csv", "12:30,18:30")),
            "run_type": str(cfg_get(self.config, "run_type", "sun")),
            "run_km": float(cfg_get(self.config, "run_km", 2.0)),
            "simulate_wait": bool(cfg_get(self.config, "simulate_wait", True)),
            "max_wait_seconds": float(cfg_get(self.config, "max_wait_seconds", 1200)),
            "path_shape": str(cfg_get(self.config, "path_shape", "oval")),
            "path_radius_m": float(cfg_get(self.config, "path_radius_m", 130)),
            "campus_lon": cfg_get(self.config, "campus_lon", swun.CAMPUS_LON),
            "campus_lat": cfg_get(self.config, "campus_lat", swun.CAMPUS_LAT),
            "device": cfg_get(self.config, "device", {}) or {},
            "request": cfg_get(self.config, "request", {}) or {},
        }

    async def initialize(self) -> None:
        self.settings = self._settings()
        self.service = TsnService(self.settings, self.data_dir, token_updater=self._persist_token)
        self.scheduler = RunScheduler(self.store, self.service, self.settings)
        self.scheduler.set_event_handler(self._push_events)
        if self.settings["scheduler_enabled"]:
            self.scheduler.start()
            logger.info(f"[tsn_run] 自动跑已启动，每天 {self.settings['initial_time']} 触发")

    def _persist_token(self, account_name: str, tokens: Dict[str, Any]) -> None:
        """服务端轮换 token 后立刻回写，避免下次被判失效。"""
        if not account_name or not tokens:
            return

        def apply(acc: Dict[str, Any]) -> None:
            if tokens.get("refresh_token"):
                acc["refresh_token"] = tokens["refresh_token"]
            if tokens.get("access_token"):
                acc["access_token"] = tokens["access_token"]

        try:
            self.store.update(account_name, apply)
        except Exception:
            pass

    async def terminate(self) -> None:
        if self.scheduler:
            await self.scheduler.stop()

    # ------------------------------------------------------------ 内部工具
    def _refresh_settings(self) -> None:
        """刷新配置；service/scheduler 没建过就顺手建好，避免命令依赖初始化顺序。"""
        self.settings = self._settings()
        if self.service is None:
            self.service = TsnService(self.settings, self.data_dir, token_updater=self._persist_token)
        else:
            self.service.settings = self.settings
        if self.scheduler is None:
            self.scheduler = RunScheduler(self.store, self.service, self.settings)
            self.scheduler.set_event_handler(self._push_events)
        else:
            self.scheduler.settings = self.settings

    async def _push_events(self, events: List[Dict[str, Any]]) -> None:
        targets = self.store.list_notify_targets()
        if not targets:
            return
        lines = []
        for event in events:
            account = event["account"]
            result = event["result"] or {}
            name = account.get("name")
            if event["event"] == "success":
                lines.append(
                    f"✅ {name} {result.get('run_type_label', '')} {result.get('distance_km')}km "
                    f"用时{result.get('duration_s')}s 步数{result.get('steps')}（{event.get('slot')}）")
            else:
                tail = "" if event.get("final") else "，稍后重试"
                lines.append(f"❌ {name} {event.get('slot')} 失败：{result.get('message') or result}{tail}")
        if not lines:
            return
        text = "【体适能自动跑】\n" + "\n".join(lines)
        for target in targets:
            try:
                await self.context.send_message(str(target["umo"]), MessageChain().message(text))
            except Exception as exc:
                logger.warning(f"[tsn_run] 通知发送失败: {exc}")

    async def _run_and_report(self, event: AstrMessageEvent, account: Dict[str, Any]) -> None:
        """后台执行一次，完成后回消息给触发者。"""
        umo = getattr(event, "unified_msg_origin", "") or ""
        try:
            result = await self.service.execute(account, trigger="manual")
            text = (f"✅ {account['name']} 完成\n"
                    f"项目：{result['run_type_label']}　距离：{result['distance_km']}km　"
                    f"用时：{result['duration_s']}s　步数：{result['steps']}\n"
                    f"路径来源：{result['path_source']}\n"
                    f"记录ID：{result.get('record_id') or '-'}　"
                    f"判定：{(result.get('verdict') or {}).get('remark') or '已提交'}")
            if result.get("note"):
                text += f"\n备注：{result['note']}"
        except Exception as exc:
            text = f"❌ {account['name']} 失败：{exc}"
        if umo:
            try:
                await self.context.send_message(umo, MessageChain().message(text))
            except Exception:
                pass

    # ------------------------------------------------------------ 命令
    @filter.command("trhelp")
    async def trhelp(self, event: AstrMessageEvent):
        """查看体适能自动跑的全部命令。"""
        yield event.plain_result(HELP_TEXT)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("tradd")
    async def tradd(self, event: AstrMessageEvent):
        """添加账号：/tradd <别名> <学号> <密码>"""
        self._refresh_settings()
        args = rest_args(event)
        if len(args) < 3:
            yield event.plain_result(
                "用法：/tradd <别名> <学号> <密码>\n"
                "· 密码是体适能账号的密码（不是统一认证的密码，两个不一样）\n"
                "· 没设过体适能密码的话，去 H5 登录页点「忘记密码」设一个\n"
                f"· {swun.H5_LOGIN_URL}")
            return
        name, username, password = args[0], args[1], args[2]
        if self.store.get(name):
            yield event.plain_result(f"别名已存在：{name}")
            return
        profile = swun.profile()
        account = {
            "name": name,
            "school_code": profile["school_code"],
            "school_name": profile["school_name"],
            "cloud_url": profile["cloud_url"],
            "open_id": profile["open_id"],
            "device_id": __import__("uuid").uuid4().hex,
            "username": str(username),
            "password": password,
            "campus_lon": swun.CAMPUS_LON,
            "campus_lat": swun.CAMPUS_LAT,
        }
        client = None
        try:
            client = TsnClient(
                school_code=account["school_code"],
                cloud_url=account["cloud_url"],
                open_id=account["open_id"],
                device_id=account["device_id"],
                device=self.settings.get("device") or {},
                timeout=float((self.settings.get("request") or {}).get("timeout", 20)),
            )
            tokens = await client.login_with_password(username, password)
            client.set_token(tokens["access_token"])
            account["refresh_token"] = str(tokens.get("refresh_token") or "")
            account["access_token"] = tokens["access_token"]
            info = await client.get_login_user_info()
            account["uid"] = str(info.get("basUserId") or info.get("id") or "")
            account["student_id"] = str(info.get("studentId") or "")
            account["student_name"] = str(info.get("nickName") or "")
            account["username"] = str(info.get("userName") or username)
            account["password"] = password
            summary = await client.sum_exercise_record()
            open_types = [RUN_TYPE_LABEL[k] for k in ("morning", "sun", "freedom")
                          if str((summary.get({"morning": "morningRun", "sun": "sunRun",
                                               "freedom": "freedomRun"}[k]) or {}).get("isShow")) == "1"]
        except Exception as exc:
            # 项目列表只是附加信息：账号被禁跑时这个接口会 403，不能因此拒绝添加
            if account.get("uid"):
                open_types = None
            else:
                yield event.plain_result(f"验证失败，账号未添加：{exc}")
                return
        finally:
            if client:
                await client.close()
        account["open_types"] = open_types
        try:
            saved = self.store.add(account)
        except Exception as exc:
            yield event.plain_result(str(exc))
            return
        yield event.plain_result(
            f"已添加：{saved['name']}\n"
            f"学校：{saved['school_name']}（{saved['school_code']}）\n"
            f"学号：{mask(saved.get('username') or '')}　姓名：{saved.get('student_name') or '-'}\n"
            f"当前开放项目：{'、'.join(saved.get('open_types') or []) or '查不到（账号可能被限制跑步）'}\n"
            f"默认每天 {self.settings['initial_time']} 自动跑，也可 /trnow {saved['name']} 立刻试一次")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trlist")
    async def trlist(self, event: AstrMessageEvent):
        """列出全部账号、启停状态和最近一次结果。"""
        accounts = self.store.list_accounts()
        if not accounts:
            yield event.plain_result("还没有账号，用 /tradd 添加")
            return
        lines = [f"共 {len(accounts)} 个账号："]
        for acc in accounts:
            state = acc.get("scheduler_state") or {}
            last = acc.get("last_result") or {}
            flag = "✅" if acc.get("enabled", True) else "⏸"
            mark = "今天已完成" if state.get("date") == datetime.now().date().isoformat() and state.get("succeeded") else "待执行"
            tail = ""
            if last:
                tail = f"　最近：{'成功' if last.get('success') else '失败'}"
            lines.append(
                f"{flag} {acc.get('name')}（{acc.get('school_name') or acc.get('school_code')}）"
                f" {acc.get('run_type')}/{acc.get('run_km')}km {mark}{tail}")
        yield event.plain_result("\n".join(lines))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trnow")
    async def trnow(self, event: AstrMessageEvent):
        """立即跑一次：/trnow <别名|all>"""
        self._refresh_settings()
        args = rest_args(event)
        selector = args[0] if args else ""
        accounts = self.store.match(selector, include_disabled=True)
        if not accounts:
            yield event.plain_result("没有匹配的账号，先用 /trlist 看看")
            return
        for account in accounts:
            asyncio.create_task(self._run_and_report(event, account))
        yield event.plain_result(
            f"已开始执行 {len(accounts)} 个账号，跑步过程会模拟真实用时（约 10 分钟），完成后在这里汇报。")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trstat")
    async def trstat(self, event: AstrMessageEvent):
        """查询有效次数与里程：/trstat <别名|all>"""
        self._refresh_settings()
        args = rest_args(event)
        accounts = self.store.match(args[0] if args else "all", include_disabled=True)
        if not accounts:
            yield event.plain_result("没有匹配的账号")
            return
        lines = []
        for account in accounts:
            try:
                data = await self.service.stats(account)
                parts = [f"{v['label']}:{v['success']}次/{v['range']}km" for v in data.values()]
                lines.append(f"{account['name']}　" + "　".join(parts))
            except Exception as exc:
                lines.append(f"{account['name']}　查询失败：{exc}")
        yield event.plain_result("\n".join(lines))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trset")
    async def trset(self, event: AstrMessageEvent):
        """修改账号参数：/trset <别名> km=2.5 type=sun time=06:30 enable=false"""
        self._refresh_settings()
        args = rest_args(event)
        if not args:
            yield event.plain_result("用法：/trset <别名> km=2.5 type=sun time=06:30 enable=false")
            return
        name = args[0]
        changes = parse_kv(args[1:])
        if not changes:
            yield event.plain_result("至少给一个参数，例如 km=2.5")
            return

        def apply(acc: Dict[str, Any]) -> None:
            if "km" in changes:
                acc["run_km"] = float(changes["km"])
            if "type" in changes:
                value = changes["type"].lower()
                if value not in RUN_TYPE_LABEL:
                    raise ValueError("type 只能是 morning / sun / freedom")
                acc["run_type"] = value
            if "time" in changes:
                acc["schedule_time"] = changes["time"]
            if "enable" in changes:
                acc["enabled"] = changes["enable"].lower() in ("1", "true", "yes", "on")
            if "history" in changes:
                acc["use_history_path"] = changes["history"].lower() in ("1", "true", "yes", "on")

        try:
            updated = self.store.update(name, apply)
        except Exception as exc:
            yield event.plain_result(str(exc))
            return
        yield event.plain_result(
            f"已更新 {updated['name']}：{updated.get('run_type')}/{updated.get('run_km')}km "
            f"时间 {updated.get('schedule_time') or self.settings['initial_time']} "
            f"{'启用' if updated.get('enabled') else '停用'}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trtoken")
    async def trtoken(self, event: AstrMessageEvent):
        """换一个新的 refresh_token：/trtoken <别名> <refresh_token>"""
        self._refresh_settings()
        args = rest_args(event)
        if len(args) < 2:
            yield event.plain_result("用法：/trtoken <别名> <refresh_token>")
            return
        name, refresh = args[0], args[1]
        account = self.store.get(name)
        if not account:
            yield event.plain_result(f"没有这个账号：{name}")
            return
        account["refresh_token"] = refresh
        client = None
        try:
            client = await self.service.client_for(account)
            info = await client.get_login_user_info()
            kept = self.store.update(name, lambda acc: acc.__setitem__("refresh_token",
                                                                      account.get("refresh_token") or refresh))
        except Exception as exc:
            yield event.plain_result(f"新 token 验证失败，未保存：{exc}")
            return
        finally:
            if client:
                await client.close()
        yield event.plain_result(
            f"已更新 {name} 的 refresh_token\n"
            f"学号：{mask(str(info.get('userName') or ''))}　姓名：{info.get('nickName') or '-'}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trdel")
    async def trdel(self, event: AstrMessageEvent):
        """删除账号：/trdel <别名>"""
        args = rest_args(event)
        if not args:
            yield event.plain_result("用法：/trdel <别名>")
            return
        try:
            removed = self.store.delete(args[0])
        except Exception as exc:
            yield event.plain_result(str(exc))
            return
        yield event.plain_result(f"已删除：{removed.get('name')}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trbind")
    async def trbind(self, event: AstrMessageEvent):
        """把当前会话设为自动跑结果的通知目标。"""
        umo = getattr(event, "unified_msg_origin", "")
        try:
            created = self.store.bind_notify(umo, getattr(event, "session_id", "") or "")
        except Exception as exc:
            yield event.plain_result(str(exc))
            return
        total = len(self.store.list_notify_targets())
        yield event.plain_result(
            ("已绑定当前会话为通知目标" if created else "当前会话已在通知目标中") + f"，共 {total} 个。")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("trunbind")
    async def trunbind(self, event: AstrMessageEvent):
        """取消当前会话的通知绑定。"""
        umo = getattr(event, "unified_msg_origin", "")
        changed = self.store.unbind_notify(umo)
        total = len(self.store.list_notify_targets())
        yield event.plain_result(("已解绑" if changed else "当前会话未绑定") + f"，剩余 {total} 个通知目标。")
