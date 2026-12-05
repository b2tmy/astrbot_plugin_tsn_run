"""合格判定的离线回归测试（不联网、不依赖 pytest）。

跑法（在插件根目录）：python tests/test_payload.py
重点覆盖时长区间的上下限：低于 startQualifiedTime 或高于 endQualifiedTime
都必须判为不合格。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tsn_mod.payload import (  # noqa: E402
    adaptive_end_qualified_time,
    build_submit_extras,
    is_valid,
    qualification_detail,
)

# 距离和步数都达标，只考验时长区间
SETTING = {
    "totalRange": 2.0,
    "step": 2000,
    "isStepRecursion": 1,
    "startQualifiedTime": 10,
    "endQualifiedTime": 20,
}


def test_time_window() -> None:
    # 低于下限
    assert not is_valid(SETTING, 60, 2000, 2000), "1 分钟不应合格"
    assert not is_valid(SETTING, 9.9 * 60, 2000, 2000), "低于下限 10 分钟不应合格"
    # 高于上限
    assert not is_valid(SETTING, 20.1 * 60, 2000, 2000), "超过上限 20 分钟不应合格"
    assert not is_valid(SETTING, 60 * 60, 2000, 2000), "远超上限不应合格"
    # 区间内
    assert is_valid(SETTING, 10 * 60, 2000, 2000), "10 分钟应合格"
    assert is_valid(SETTING, 15 * 60, 2000, 2000), "15 分钟应合格"
    assert is_valid(SETTING, 20 * 60, 2000, 2000), "20 分钟应合格"
    # 报给学校的字段必须和判定一致
    assert build_submit_extras(SETTING, elapsed_s=60, distance_m=2000, steps=2000)["isValid"] == 0
    assert build_submit_extras(SETTING, elapsed_s=15 * 60, distance_m=2000, steps=2000)["isValid"] == 1
    assert qualification_detail(SETTING, 60, 2000, 2000)["isValid"] == 0


def test_other_conditions_still_work() -> None:
    assert not is_valid(SETTING, 15 * 60, 1900, 2000), "距离不足不应合格"
    assert not is_valid(SETTING, 15 * 60, 2000, 1999), "步数不足不应合格"


def test_unlimited_end_and_start() -> None:
    unlimited_end = {**SETTING, "startQualifiedTime": 0, "endQualifiedTime": -1}
    assert is_valid(unlimited_end, 60 * 60, 2000, 2000), "end=-1 时不应限制上限"
    no_min = {**SETTING, "startQualifiedTime": -1, "endQualifiedTime": 20}
    assert is_valid(no_min, 60, 2000, 2000), "start=-1 时不应限制下限"
    assert not is_valid(no_min, 20.1 * 60, 2000, 2000), "start=-1 时仍应限制上限"


def test_end_scales_with_distance() -> None:
    # 距离超过 totalRange 时，endQualifiedTime 按比例放大（与现有规划逻辑一致）
    setting = {**SETTING, "startQualifiedTime": 0, "endQualifiedTime": 15}
    scaled = adaptive_end_qualified_time(setting, 2500)
    assert scaled == 19, f"15 分钟按 1.25 倍应放大到 19 分钟，实际 {scaled}"
    assert is_valid(setting, 18 * 60, 2500, 2500), "放大后的区间内应合格"
    assert not is_valid(setting, 19.1 * 60, 2500, 2500), "超过放大后的上限不应合格"


def main() -> None:
    test_time_window()
    test_other_conditions_still_work()
    test_unlimited_end_and_start()
    test_end_scales_with_distance()
    print("✅ 合格判定回归测试通过")


if __name__ == "__main__":
    main()
