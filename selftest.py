"""不需要 AstrBot 环境的离线自检：验证轨迹生成、步数分桶、合格性判定。

跑法（在插件根目录）：python selftest.py
"""
from __future__ import annotations

import time

from tsn_mod import (
    allocate_buckets,
    build_submit_extras,
    build_track,
    plan_step_stride,
    plan_time_bounds,
    qualification_detail,
    synth_loop,
    to_legacy_points,
)

SETTING = {
    "totalRange": 2.0,
    "step": 2000,
    "isStepRecursion": 1,
    "startQualifiedTime": 0,
    "endQualifiedTime": 15,
    "userOpenDevelop": False,
    "identify": "selftest",
}


def main() -> None:
    path = synth_loop(103.9659, 30.5626, radius_m=130, target_length_m=800, seed=7)
    print(f"合成环线: {len(path)} 点")

    need_m = 2.0 * 1000
    bounds = plan_time_bounds(SETTING, need_m)
    plan_s = min(2.0 * 5.0 * 60, bounds["max_s"]) if bounds["max_s"] else 2.0 * 5.0 * 60
    plan_s = max(plan_s, bounds["min_s"])
    step_plan = plan_step_stride(SETTING, need_m)
    print(f"时长窗口 {bounds} -> 计划 {plan_s:.0f}s")
    print(f"步数规划 {step_plan}")

    track = build_track(
        path,
        need_distance_m=need_m,
        start_timestamp_ms=int(time.time() * 1000),
        plan_use_time_s=plan_s,
        stride_override_m=step_plan["stride_m"],
    )
    buckets = allocate_buckets(track.step_intervals())
    points = to_legacy_points(track)
    steps = sum(buckets)
    detail = qualification_detail(SETTING, track.elapsed_s, track.total_distance_m, steps)
    print(f"距离 {track.total_distance_m:.1f}m / 用时 {track.elapsed_s:.0f}s / 点数 {len(points)}")
    print(f"步数分桶 {len(buckets)} 桶，合计 {steps}")
    print(f"合格性 {detail}")
    extras = build_submit_extras(SETTING, elapsed_s=track.elapsed_s,
                                distance_m=track.total_distance_m, steps=steps)
    print(f"提交附加字段 {extras}")
    assert detail["isValid"] == 1, "自检失败：isValid 应为 1"
    # 末尾两点会被改成暂停状态并共享同一个累计步数（和官方轨迹一致），
    # 所以用倒数第二点比对总量，允许末尾一两步的差异。
    assert abs(points[-2]["e"] - sum(buckets)) <= 5, "自检失败：分桶合计与累计步数偏差过大"
    print(f"末点累计步数 {points[-2]['e']} vs 分桶合计 {sum(buckets)}（末尾暂停段允许少量差异）")
    print("\n✅ 离线自检通过")


if __name__ == "__main__":
    main()
