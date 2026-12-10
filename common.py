"""插件公共工具：数据目录、配置读取、命令参数解析。"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any, Dict, List

PLUGIN_NAME = "astrbot_plugin_tsn_run"


def resolve_data_dir() -> Path:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        return Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_NAME
    except Exception:
        return Path(__file__).resolve().parent / "data"


def cfg_get(config: Any, key: str, default: Any = None) -> Any:
    try:
        return config.get(key, default)
    except Exception:
        return default


def rest_args(event: Any) -> List[str]:
    """取命令后面的参数，支持引号。"""
    text = str(getattr(event, "message_str", "") or "").strip()
    if not text:
        return []
    parts = text.split(maxsplit=1)
    if len(parts) == 1:
        return []
    try:
        return shlex.split(parts[1])
    except ValueError:
        return parts[1].split()


def parse_kv(tokens: List[str]) -> Dict[str, str]:
    """把 km=2.5 type=sun 这种形式解析成字典。"""
    out: Dict[str, str] = {}
    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            out[key.strip().lower()] = value.strip()
    return out


def mask(text: str) -> str:
    value = str(text or "")
    if len(value) <= 4:
        return value
    return "*" * (len(value) - 4) + value[-4:]
