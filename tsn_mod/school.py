"""学校档案解析：只要给学校代码，就能拿到入口域名和 openId（签名要用）。"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Dict, Optional

import httpx

BASE_HOST = "https://m.boxkj.com"
LIST_URL = f"{BASE_HOST}/app/sch/listSchoolDatas"
APP_SECRET = "e8167ef026cbc5e456ab837d9d6d9254"

_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
CACHE_SECONDS = 6 * 3600


def _signed(params: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(params)
    merged.update({"appId": "move", "appSecret": APP_SECRET,
                   "timestamp": str(int(time.time() * 1000))})
    plain = "&".join(f"{k}={merged[k]}" for k in sorted(merged))
    merged["sign"] = hashlib.md5(plain.encode()).hexdigest()
    return merged


async def _load_schools(force: bool = False) -> list:
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["ts"] < CACHE_SECONDS:
        return _CACHE["data"]
    headers = {
        "Host": "m.boxkj.com",
        "channel": "Android",
        "version": "20260",
        "type": "0",
        "user-agent": "okhttp/4.9.0",
    }
    async with httpx.AsyncClient(timeout=25) as client:
        resp = await client.post(LIST_URL, data=_signed({}), headers=headers)
        payload = resp.json()
    if str(payload.get("returnCode")) != "200":
        raise RuntimeError(f"学校列表获取失败: {payload.get('returnMsg') or payload}")
    data = payload.get("data") or []
    _CACHE["ts"] = now
    _CACHE["data"] = data
    return data


async def find_school(school_code: str) -> Optional[Dict[str, Any]]:
    target = str(school_code or "").strip().lower()
    for school in await _load_schools():
        if str(school.get("schoolCode") or "").lower() == target:
            lan_url = str(school.get("lan_url") or "").strip()
            return {
                "school_id": school.get("school_id"),
                "school_name": school.get("school_name"),
                "school_code": school.get("schoolCode"),
                "cloud_url": lan_url or "",
                "open_id": school.get("openId"),
                "sys_type": school.get("sysType"),
            }
    return None


async def search_schools(keyword: str, limit: int = 10) -> list:
    text = str(keyword or "").strip()
    result = []
    for school in await _load_schools():
        name = str(school.get("school_name") or "")
        code = str(school.get("schoolCode") or "")
        if text in name or text.lower() in code.lower():
            result.append({"school_name": name, "school_code": code,
                           "sys_type": school.get("sysType")})
            if len(result) >= limit:
                break
    return result
