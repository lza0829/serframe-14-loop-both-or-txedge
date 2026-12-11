#!/usr/bin/env python3
"""回路对读验收驱动（只依赖标准库）。

按题面顺序核验：
1. 复跑回路波形仿真门（scripts/run_loop_gate.sh，四套样本）；
2. 从同一份波形事实计算两套标准下的灯色矩阵，硬性断言：
   - S1 发沿完整·收字掐空：收发同边=灭，只核发沿=绿（一过一灭、截然相反）；
   - S2 发沿故意弄坏：两套标准同灭；
   - S3 收发完整对齐：两套标准同绿；
   - S4 部分收字掐空：按同一口径随标准互换；
3. 切换标准后，用全新 Python 进程读回持久化状态（冷启动等价验证）；
4. 双线程并行读取邻线甲/乙槽，确认旁路读数维持分开、未被回路改动波及；
5. 可选 --api URL：核验 /api/loop、/api/txwave、/api/suite 三页
   共用同一标准与同一组样本灯色，并经 HTTP 切换标准后灯色互换、重启无关。

用法：
  python3 harness/loop_accept.py [--api http://127.0.0.1:13000] [--report]
退出码 0 表示全部验收项通过。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness import dual_slot, loop_std  # noqa: E402

REPORT = ROOT / "data" / "runs" / "loop_acceptance_report.txt"

lines: list[str] = []
failures: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    lines.append(msg)


def check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    log(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        failures.append(name)
    return ok


def http_json(method: str, url: str, body: dict | None = None, timeout: int = 240) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cold_read_standard() -> str:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + (":" + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "harness.loop_std", "get"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cold read failed: {proc.stderr}")
    return json.loads(proc.stdout)["standard"]


def main() -> int:
    api_base = None
    if "--api" in sys.argv:
        api_base = sys.argv[sys.argv.index("--api") + 1].rstrip("/")

    initial_standard = loop_std.load_standard()
    log("=" * 72)
    log("串帧 · 回路对读验收驱动")
    log(f"ROOT={ROOT}")
    log(f"初始持久化标准={initial_standard}（{loop_std.standard_meta(initial_standard)['label']}）")
    log("=" * 72)

    # ---- 1. 复跑四套回路样本仿真门 -------------------------------------
    log("\n[1] 复跑回路波形仿真门 scripts/run_loop_gate.sh")
    ok_run, gate_log = loop_std.run_loop_gate()
    log("\n".join(gate_log.splitlines()[-12:]))
    check("回路波形仿真门退出码为 0", ok_run)
    status = loop_std.gate_log_status()
    check("loop_gate.log 含 LOOP_GATE_PASS 且无 LOOP_GATE_FAIL", status["pass"], status["marker"])

    verdict_require = loop_std.evaluate(loop_std.REQUIRE)
    verdict_tx = loop_std.evaluate(loop_std.TX_ONLY)
    matrix = verdict_require["matrix"]

    log("\n[2] 四套样本 × 两套标准灯色矩阵（事实来自同一份钩后波形日志）")
    log(f"{'样本':22s} {'收发同边':10s} {'只核发沿':10s} {'题面预期':28s}")
    manifest = loop_std.load_manifest()
    for c in manifest["cases"]:
        row = matrix[c["key"]]
        exp = c["expected_light"]
        log(
            f"{c['id']} {c['name'][:16]:16s} {row[loop_std.REQUIRE]:10s} "
            f"{row[loop_std.TX_ONLY]:10s} {exp[loop_std.REQUIRE]}/{exp[loop_std.TX_ONLY]}"
        )

    check(
        "S1 掐空收字：同边灭 / 只核发沿绿（截然相反）",
        matrix["cut_rx_empty"] == {loop_std.REQUIRE: loop_std.LIGHT_OFF, loop_std.TX_ONLY: loop_std.LIGHT_GREEN},
        str(matrix["cut_rx_empty"]),
    )
    check(
        "S2 发沿弄坏：两种标准同灭",
        matrix["tx_broken"] == {loop_std.REQUIRE: loop_std.LIGHT_OFF, loop_std.TX_ONLY: loop_std.LIGHT_OFF},
        str(matrix["tx_broken"]),
    )
    check(
        "S3 完整对齐：两种标准同绿",
        matrix["aligned_ok"] == {loop_std.REQUIRE: loop_std.LIGHT_GREEN, loop_std.TX_ONLY: loop_std.LIGHT_GREEN},
        str(matrix["aligned_ok"]),
    )
    check(
        "S4 部分掐空：同边灭 / 只核发沿绿（贯彻同一标准规则）",
        matrix["cut_rx_partial"] == {loop_std.REQUIRE: loop_std.LIGHT_OFF, loop_std.TX_ONLY: loop_std.LIGHT_GREEN},
        str(matrix["cut_rx_partial"]),
    )
    check("四套样本 CASE_CHECK 全部 PASS", verdict_require["gate_reproduced"])
    check("灯色与夹具 manifest 预期逐一相符", verdict_require["expected_lights_match_manifest"])

    # ---- 3. 切换到另一面 + 冷进程持久化 --------------------------------
    log("\n[3] 切换验收标准到另一面（loop_tx_only 只核发沿）")
    loop_std.set_standard(loop_std.TX_ONLY)
    active = loop_std.evaluate()
    s1 = next(s for s in active["samples"] if s["key"] == "cut_rx_empty")
    check("切换后活动标准=loop_tx_only", active["standard"] == loop_std.TX_ONLY, active["label"])
    check("切换后 S1 通关灯互换为绿", s1["light"] == loop_std.LIGHT_GREEN, f"S1.light={s1['light']}")
    check("切换后 S2 仍灭", next(s for s in active["samples"] if s["key"] == "tx_broken")["light"] == "off")
    check("切换后 S3 仍绿", next(s for s in active["samples"] if s["key"] == "aligned_ok")["light"] == "green")

    cold = cold_read_standard()
    check("全新进程冷读持久化标准仍为 loop_tx_only", cold == loop_std.TX_ONLY, f"cold={cold}")

    # 再切回收发同边，验证反向切换与冷读
    loop_std.set_standard(loop_std.REQUIRE)
    cold2 = cold_read_standard()
    active_req = loop_std.evaluate()
    s1_req = next(s for s in active_req["samples"] if s["key"] == "cut_rx_empty")
    check("切回收发同边后冷读一致", cold2 == loop_std.REQUIRE, f"cold={cold2}")
    check("切回后 S1 灯换回灭", s1_req["light"] == "off", f"S1.light={s1_req['light']}")

    # ---- 4. 邻线禁串：双线程并行读取维持原样 ---------------------------
    log("\n[4] 邻线禁串旁路读数：双线程并行读取确认")
    probe = dual_slot.probe_parallel()
    log(f"甲槽读数: {' '.join(probe['a'])}")
    log(f"乙槽读数: {' '.join(probe['b'])}")
    check("双线程并行读取两槽均非空且不相同（未串改）", probe["ok"], probe["note"])
    check("甲槽维持 11/22/33", probe["a"][:3] == ["11", "22", "33"], str(probe["a"]))
    check("乙槽维持 AA/BB/CC", probe["b"][:3] == ["AA", "BB", "CC"], str(probe["b"]))

    # ---- 5. 可选：活 API 三页同调 --------------------------------------
    if api_base:
        log(f"\n[5] 活 API 三页同调核验 {api_base}")
        try:
            loop = http_json("GET", f"{api_base}/api/loop")
            check("GET /api/loop 返回当前标准", loop.get("standard") == loop_std.REQUIRE, loop.get("standard", ""))
            api_lights = {s["key"]: s["light"] for s in loop.get("loop_samples", [])}
            local_lights = {s["key"]: s["light"] for s in active_req["samples"]}
            check("回路对读页灯色与本地核心一致", api_lights == local_lights, f"api={api_lights}")

            switched = http_json(
                "POST", f"{api_base}/api/loop/standard", {"standard": loop_std.TX_ONLY}
            )
            sw_lights = {s["key"]: s["light"] for s in switched.get("loop_samples", [])}
            check("API 切到只核发沿后 S1 变绿", sw_lights.get("cut_rx_empty") == "green", str(sw_lights))
            check("API 切换响应标准一致", switched.get("standard") == loop_std.TX_ONLY)

            tx = http_json("POST", f"{api_base}/api/txwave")
            tx_align = tx.get("loop_alignment", {})
            check("发沿线拍页共用同一标准", tx_align.get("standard") == loop_std.TX_ONLY, str(tx_align.get("standard")))
            check(
                "发沿线拍页 S1 灯与回路页同调（绿）",
                {s["key"]: s["light"] for s in tx.get("loop_samples", [])}.get("cut_rx_empty") == "green",
            )
            check("发沿线拍仿真门 ok", tx.get("ok") is True, str(tx.get("ok")))

            suite = http_json("POST", f"{api_base}/api/suite", timeout=420)
            su_align = suite.get("loop_alignment", {})
            su_lights = {s["key"]: s["light"] for s in suite.get("loop_samples", [])}
            check("通关并卷页共用同一标准", su_align.get("standard") == loop_std.TX_ONLY, str(su_align.get("standard")))
            check("通关并卷页 S1 灯随标准互换为绿", su_lights.get("cut_rx_empty") == "green", str(su_lights))
            check("通关并卷页 S2 仍灭、S3 仍绿", su_lights.get("tx_broken") == "off" and su_lights.get("aligned_ok") == "green")
            check("通关并卷总闸（仿真+综合+邻线）为绿", suite.get("ok") is True, suite.get("summary", ""))

            nb = http_json("POST", f"{api_base}/api/neighbor")
            check("邻线禁串页 API 仍过（双线激励+双线程读）", nb.get("ok") is True, nb.get("summary", ""))

            # 经 API 切回默认标准，保持交付态一致
            http_json("POST", f"{api_base}/api/loop/standard", {"standard": initial_standard})
            restored = http_json("GET", f"{api_base}/api/loop")
            check("API 标准已还原为交付初始值", restored.get("standard") == initial_standard, restored.get("standard", ""))
        except Exception as exc:  # noqa: BLE001
            check("活 API 核验可连通且全部完成", False, repr(exc))
    else:
        log("\n[5] 跳过活 API 核验（传 --api http://127.0.0.1:13000 可核验三页同调）")

    # ---- 收尾：还原驱动开始前的标准 -------------------------------------
    if loop_std.load_standard() != initial_standard:
        loop_std.set_standard(initial_standard)
    log("\n" + "=" * 72)
    if failures:
        log(f"LOOP_ACCEPT_FAIL {len(failures)} 项未过: {failures}")
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 1
    log("LOOP_ACCEPT_PASS 四套回路样本双标准对照、切换互换、冷启动持久化、邻线并行读、三页同调全部核验通过")
    log(f"报告已写入 {REPORT.relative_to(ROOT)}")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
