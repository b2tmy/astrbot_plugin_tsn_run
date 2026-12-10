"""账号与通知目标的 JSON 存储（线程安全，原子写入）。"""
from __future__ import annotations

import json
import threading
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ALL_SELECTORS = {"all", "全部", "*"}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class AccountStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "accounts.json"
        self._lock = threading.RLock()
        if not self.db_path.exists():
            self._write(self._blank())

    @staticmethod
    def _blank() -> Dict[str, Any]:
        return {"version": 1, "notify_targets": [], "accounts": []}

    def _read(self) -> Dict[str, Any]:
        if not self.db_path.exists():
            return self._blank()
        try:
            data = json.loads(self.db_path.read_text(encoding="utf-8"))
        except Exception:
            return self._blank()
        if not isinstance(data, dict):
            return self._blank()
        data.setdefault("version", 1)
        data.setdefault("notify_targets", [])
        data.setdefault("accounts", [])
        return data

    def _write(self, data: Dict[str, Any]) -> None:
        tmp = self.db_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.db_path)

    # ---------------------------------------------------------------- 账号
    def list_accounts(self) -> List[Dict[str, Any]]:
        with self._lock:
            return deepcopy(self._read()["accounts"])

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        target = str(name or "").strip().casefold()
        with self._lock:
            for account in self._read()["accounts"]:
                if str(account.get("name") or "").strip().casefold() == target:
                    return deepcopy(account)
        return None

    def add(self, record: Dict[str, Any]) -> Dict[str, Any]:
        rec = deepcopy(record)
        rec.setdefault("enabled", True)
        rec.setdefault("run_type", "sun")
        rec.setdefault("run_km", 2.0)
        rec.setdefault("use_history_path", True)
        rec.setdefault("schedule_time", "")
        rec.setdefault("notify_umo", "")
        rec.setdefault("scheduler_state", {})
        rec.setdefault("last_result", None)
        rec.setdefault("created_at", now_iso())
        rec.setdefault("updated_at", now_iso())
        with self._lock:
            data = self._read()
            for account in data["accounts"]:
                if str(account.get("name") or "").strip().casefold() == str(rec.get("name") or "").strip().casefold():
                    raise ValueError(f"别名已存在: {rec.get('name')}，用 /trset 修改或先 /trdel")
            data["accounts"].append(rec)
            self._write(data)
        return deepcopy(rec)

    def update(self, name: str, updater: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        target = str(name or "").strip().casefold()
        with self._lock:
            data = self._read()
            for account in data["accounts"]:
                if str(account.get("name") or "").strip().casefold() == target:
                    updater(account)
                    account["updated_at"] = now_iso()
                    self._write(data)
                    return deepcopy(account)
        raise KeyError(f"未找到账号: {name}")

    def delete(self, name: str) -> Dict[str, Any]:
        target = str(name or "").strip().casefold()
        with self._lock:
            data = self._read()
            for index, account in enumerate(data["accounts"]):
                if str(account.get("name") or "").strip().casefold() == target:
                    removed = data["accounts"].pop(index)
                    self._write(data)
                    return deepcopy(removed)
        raise KeyError(f"未找到账号: {name}")

    def match(self, selector: Optional[str], *, include_disabled: bool = False) -> List[Dict[str, Any]]:
        text = str(selector or "").strip()
        accounts = self.list_accounts()
        if text and text.casefold() not in ALL_SELECTORS:
            accounts = [a for a in accounts
                        if str(a.get("name") or "").strip().casefold() == text.casefold()]
        if not include_disabled:
            accounts = [a for a in accounts if bool(a.get("enabled", True))]
        return accounts

    # ---------------------------------------------------------------- 通知
    def list_notify_targets(self) -> List[Dict[str, Any]]:
        with self._lock:
            return deepcopy(self._read()["notify_targets"])

    def bind_notify(self, umo: str, label: str = "") -> bool:
        text = str(umo or "").strip()
        if not text:
            raise ValueError("缺少会话标识")
        with self._lock:
            data = self._read()
            for item in data["notify_targets"]:
                if str(item.get("umo") or "") == text:
                    if label:
                        item["label"] = label
                    self._write(data)
                    return False
            data["notify_targets"].append({"umo": text, "label": label or text, "created_at": now_iso()})
            for account in data["accounts"]:
                account["notify_umo"] = text
            self._write(data)
            return True

    def unbind_notify(self, umo: str) -> bool:
        text = str(umo or "").strip()
        with self._lock:
            data = self._read()
            before = len(data["notify_targets"])
            data["notify_targets"] = [i for i in data["notify_targets"] if str(i.get("umo") or "") != text]
            changed = before != len(data["notify_targets"])
            if changed:
                self._write(data)
            return changed
