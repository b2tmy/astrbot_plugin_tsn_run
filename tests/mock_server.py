"""本地体适能模拟服务端，用来离线验证插件的完整提交流程。

只实现插件用到的那几个接口，加密/签名规则和真实服务端一致：
  * getSetting 的响应是 AES-ECB 加密的 JSON，key = md5(token+timestamp)[:16]
  * addExerciseRecord 的 param 同样加密，服务端解密后按三条合格线判定
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from Crypto.Cipher import AES

TOKEN = "mock-access-token-0001"
RECORDS = {}

SETTING = {
    "identify": "mock-identify",
    "totalRange": 2.0,
    "step": 2000,
    "isStepRecursion": 1,
    "startQualifiedTime": 0,
    "endQualifiedTime": 20,
    "isStartFace": 0,
    "isEndFace": 0,
    "isMidwayFace": 0,
    "middleFaces": [],
    "limitSpeed": 8.0,
    "endStride": 1.4,
    "endLimitStepFrequency": 240,
    "userOpenDevelop": False,
    "geofence": json.dumps([{"latitude": 30.56, "longitude": 103.96, "radius": 900}]),
    "list": [
        {"id": 1, "latitude": 30.5620, "longitude": 103.9640, "content": "打卡点1", "sort": 1},
        {"id": 2, "latitude": 30.5642, "longitude": 103.9670, "content": "打卡点2", "sort": 2},
        {"id": 3, "latitude": 30.5601, "longitude": 103.9688, "content": "打卡点3", "sort": 3},
        {"id": 4, "latitude": 30.5590, "longitude": 103.9631, "content": "打卡点4", "sort": 4},
    ],
}


def _key(timestamp: str) -> bytes:
    return hashlib.md5(f"{TOKEN}{timestamp}".encode()).hexdigest()[0:16].encode()


def _decrypt(param: str, timestamp: str) -> dict:
    raw = base64.b64decode(urllib.parse.unquote(param))
    plain = AES.new(_key(timestamp), AES.MODE_ECB).decrypt(raw)
    plain = plain[: -plain[-1]] if plain and plain[-1] <= 16 else plain
    return json.loads(plain.decode("utf-8", "replace"))


def _encrypt(payload: dict, timestamp: str) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode()
    pad = 16 - len(raw) % 16
    return base64.b64encode(AES.new(_key(timestamp), AES.MODE_ECB).encrypt(raw + bytes([pad] * pad))).decode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # 静音
        return

    def _send(self, body: dict, status: int = 200) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json;charset=UTF-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _timestamp(self) -> str:
        return self.headers.get("timestamp") or str(int(time.time() * 1000))

    # ------------------------------------------------------------------
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")

        if path.endswith("/auth/oauth/token"):
            self._send({"access_token": TOKEN, "token_type": "bearer",
                        "refresh_token": "mock-refresh", "expires_in": 86399,
                        "scope": "server", "user_id": "1001"})
            return

        if path.endswith("/addExerciseRecord"):
            form = urllib.parse.parse_qs(raw)
            param = (form.get("param") or [""])[0]
            try:
                data = _decrypt(param, self._timestamp())
            except Exception as exc:
                self._send({"code": 1, "msg": f"解码失败: {exc}"}, 200)
                return

            # ---- 风控字段校验：缺任何一个都判不合格 ----
            problems = []
            env = data.get("environment")
            if not isinstance(env, dict):
                problems.append("environment 缺失或不是对象")
            else:
                for key in ("deviceId", "oppo", "safe"):
                    if key not in env:
                        problems.append(f"environment.{key} 缺失")
                if isinstance(env.get("oppo"), str):
                    oppo = json.loads(env["oppo"])
                    expected = hashlib.md5(json.dumps(
                        {k: v for k, v in oppo.items() if k != "checksum"},
                        separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
                    if oppo.get("checksum") != expected:
                        problems.append("oppo.checksum 校验不通过")
                    if oppo.get("nonce") in (None, ""):
                        problems.append("oppo.nonce 缺失")
                    dirty = [k for k in ("root", "xposed", "emulator", "frida", "hook", "ptrace",
                                         "proxy", "vpn", "breakpoint")
                             if oppo.get(k, {}).get("result") != "false"]
                    if dirty:
                        problems.append(f"环境项被标为异常: {dirty}")
                else:
                    problems.append("environment.oppo 应为 JSON 字符串")
                if isinstance(env.get("safe"), str):
                    safe = json.loads(env["safe"])
                    if safe.get("root") != "false" or safe.get("emulator") != "false":
                        problems.append("safe 里 root/emulator 不是 false")
                    if not safe.get("supported_abis"):
                        problems.append("safe.supported_abis 缺失")
                else:
                    problems.append("environment.safe 应为 JSON 字符串")
            if data.get("appVersion") != "2.0.26":
                problems.append(f"appVersion 异常: {data.get('appVersion')}")
            if not isinstance(data.get("isFaceStatus"), str):
                problems.append("isFaceStatus 应为字符串")
            for key in ("d", "f", "m", "h"):
                if key not in data:
                    problems.append(f"风险计数 {key} 缺失")
            if "v" not in data:
                problems.append("v（App 签名哈希）缺失")

            points = json.loads(data.get("gitudeLatitude") or "[]")
            buckets = json.loads(data.get("stepNumbers") or "[]")
            distance = float(data.get("sportRange") or 0) * 1000
            elapsed = float(data.get("sportTime") or 0)
            steps = sum(buckets)
            ok = (not problems
                  and elapsed >= SETTING["startQualifiedTime"] * 60
                  and elapsed <= SETTING["endQualifiedTime"] * 60
                  and distance >= SETTING["totalRange"] * 1000
                  and steps >= SETTING["step"])
            RECORDS["MOCK-REC"] = {
                "sportStatus": "1" if ok else "2",
                "remark": "模拟服务端：合格" if ok else f"模拟服务端：{'；'.join(problems) or '不合格'}",
                "distance": distance, "elapsed": elapsed, "steps": steps,
                "points": len(points), "isValid": data.get("isValid"),
                "risk_fields": {
                    "environment": isinstance(env, dict),
                    "oppo_checksum": not any("checksum" in p for p in problems),
                    "clean_env": not any("环境项" in p for p in problems),
                    "appVersion": data.get("appVersion"),
                    "d/f/m/h": [data.get("d"), data.get("f"), data.get("m"), data.get("h")],
                    "v": bool(data.get("v")),
                },
                "problems": problems,
            }
            self._send({"code": 0, "msg": None, "data": {"ok": ok},
                        "exerciseRecordId": "MOCK-REC"})
            return

        self._send({"code": 1, "msg": f"未实现: {path}"}, 404)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        ts = self._timestamp()

        if path.endswith("/getLoginUserInfo"):
            self._send({"code": 0, "msg": None, "data": {
                "basUserId": "1001", "studentId": "20250001", "userName": "mockuser",
                "nickName": "模拟同学"}})
            return
        if path.endswith("/sumExerciseRecord"):
            self._send({"code": 0, "msg": None, "data": {
                "morningRun": {"isShow": "0", "succeed": 0, "sportType": "2"},
                "sunRun": {"isShow": "1", "succeed": 0, "sportType": "1", "runSportRange": "0.0"},
                "freedomRun": {"isShow": "0", "succeed": 0, "sportType": "0"},
            }})
            return
        if path.endswith("/getSetting"):
            self._send({"code": 0, "msg": None, "data": _encrypt(SETTING, ts)})
            return
        if path.endswith("/getExerciseStartTime"):
            self._send({"code": 0, "msg": None,
                        "data": {"startTime": str(int(time.time() * 1000) - 700_000)}})
            return
        if "/getExerciseRecord" in path:
            record_id = (urllib.parse.parse_qs(parsed.query).get("exerciseRecordId") or [""])[0]
            record = RECORDS.get(record_id)
            if not record:
                self._send({"code": 1, "msg": "记录不存在"}, 200)
                return
            self._send({"code": 0, "msg": None, "data": record})
            return
        if path.endswith("/listBasUserImageFace"):
            self._send({"code": 0, "msg": None, "data": []})
            return
        self._send({"code": 1, "msg": f"未实现: {path}"}, 404)


class MockServer:
    def __init__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def start(self) -> "MockServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    server = MockServer().start()
    print("mock server:", server.base_url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
