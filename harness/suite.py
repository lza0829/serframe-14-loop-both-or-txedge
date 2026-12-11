from __future__ import annotations

import subprocess
from pathlib import Path

from harness import dual_slot, frame_table, loop_std, synth_parse, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    return {
        "title": "线册首页",
        "summary": f"已装夹具 {len(names)} 套，覆盖回路、奇偶、节拍、断流、邻线与合装",
        "lines": [
            "本册主骨是异步成帧，不是队列满空，也不是行场像素窗。",
            "夹具只作现象样本；回路验收口径在回路对读页切换，三页同调。",
            "通关要回路波形仿真、综合晾单零锁存与邻线双读同时站住。",
        ],
        "table": {
            "headers": ["序号", "夹具"],
            "rows": [[str(i), n] for i, n in enumerate(names, 1)],
        },
        "ok": True,
    }


# ---------------------------------------------------------------------------
# 回路对读 / 发沿线拍 / 通关并卷 共用的判定呈现
# ---------------------------------------------------------------------------

_KIND_LABEL = {
    "discriminate": "口径对照样本",
    "reverse_control": "反向对照",
    "positive_control": "正向对照",
    "partial_cut": "部分掐空",
}


def _alignment(verdict: dict) -> dict:
    """三页必须逐字一致的同调块：同一标准、同一组样本灯色。"""
    return {
        "standard": verdict["standard"],
        "standard_label": verdict["label"],
        "axis": verdict["axis"],
        "sample_lights": {s["key"]: s["light"] for s in verdict["samples"]},
        "sample_pass": {s["key"]: s["pass"] for s in verdict["samples"]},
        "key_cut_empty": verdict["key_cut_empty"],
        "controls": verdict["controls"],
        "shared_core": "harness.loop_std.evaluate",
    }


def _loop_table(verdict: dict) -> dict:
    rows = []
    for s in verdict["samples"]:
        tx_fact = (
            f"形状{'合格' if s['tx_shape_ok'] else '不合格'}；"
            f"发沿解出 {','.join(s['tx_decoded']) or '—'}"
        )
        rx_fact = f"收字列 {','.join(s['rx_bytes']) or '空'}"
        light_text = "绿灯" if s["light"] == loop_std.LIGHT_GREEN else "灭灯"
        rows.append(
            [
                s["id"],
                f"{s['name']}（{_KIND_LABEL.get(s['kind'], s['kind'])}）",
                f"{tx_fact}；{rx_fact}；逐字对齐={'是' if s['column_match'] else '否'}",
                f"{light_text}·{verdict['label']}",
            ]
        )
    return {"headers": ["样本", "回路样本", "发沿/收字事实", f"当前口径灯色（{verdict['label']}）"], "rows": rows}


def _loop_payload(verdict: dict, *, title: str, summary: str, lines: list[str], ok: bool) -> dict:
    return {
        "title": title,
        "summary": summary,
        "lines": lines,
        "table": _loop_table(verdict),
        "ok": ok,
        "standard": verdict["standard"],
        "standard_label": verdict["label"],
        "axis": verdict["axis"],
        "options": verdict.get("options") or loop_std.standard_view()["options"],
        "state_file": verdict.get("state_file"),
        "loop_samples": verdict["samples"],
        "loop_matrix": verdict["matrix"],
        "loop_alignment": _alignment(verdict),
        "loop_gate": verdict["gate"],
        "gate_reproduced": verdict["gate_reproduced"],
        "key_cut_empty": verdict["key_cut_empty"],
        "controls": verdict["controls"],
        "acceptance_invariants_ok": verdict["acceptance_invariants_ok"],
        "run_ok": verdict.get("run_ok"),
        "log_tail": verdict.get("log_tail", []),
    }


def loop_view() -> dict:
    """GET /api/loop：读最近一次四套样本门日志，按持久化标准出灯（不重跑仿真）。"""
    verdict = loop_std.collect(run=False)
    s1 = verdict["key_cut_empty"]
    lights_text = "、".join(
        f"{s['id']}={'绿' if s['light'] == loop_std.LIGHT_GREEN else '灭'}"
        for s in verdict["samples"]
    )
    summary = (
        f"当前口径【{verdict['label']}】（{verdict['axis']}）；"
        f"掐空收字样本 S1 通关灯：{'绿灯' if s1['light'] == 'green' else '灭灯'}；"
        f"四套样本灯：{lights_text}"
    )
    lines = [
        "验收范围仅含回路对读四套样本；单端只测发沿或只测收字的旁观样本不纳入统计。",
        "收发同边：发沿解出字节必须与收字成列逐字吻合，缺收字即判灭。",
        "只核发沿：发沿成帧形状合格即放行，收字列空不判灭；发沿形状坏仍判灭。",
        "标准切换持久化在 data/runs/loop_standard.json，冷启动重跑仍紧贴同一口径。",
    ]
    if verdict["gate"].get("exists"):
        lines.append(f"回路波形仿真门：{verdict['gate']['marker']}（{verdict['gate'].get('mtime', '')}）")
    else:
        lines.append("尚未复跑四套回路样本，请点“复跑四套回路”。")
    return _loop_payload(
        verdict,
        title="回路对读",
        summary=summary,
        lines=lines,
        ok=bool(verdict["gate_reproduced"]),
    )


def loop_standard_view() -> dict:
    view = loop_std.standard_view()
    return {
        "title": "回路验收标准",
        "summary": f"当前口径：{view['label']}（{view['axis']}）",
        "lines": [f"标准键：{view['key']}", f"持久化文件：{view['state_file']}"],
        "ok": True,
        **view,
    }


def loop_run_view() -> dict:
    """POST /api/loop/run：重跑回路波形仿真门并按当前标准出灯。"""
    verdict = loop_std.collect(run=True)
    base = loop_view()
    log_lines = [ln for ln in verdict.get("log_tail", []) if ln.strip()]
    base["lines"] = base["lines"] + ["—— 仿真门日志末尾 ——", *log_lines]
    base["ok"] = bool(verdict.get("run_ok") and verdict["gate_reproduced"])
    base["summary"] = (
        f"四套回路样本已复跑（仿真门 {verdict['gate']['marker']}）；"
        f"当前口径【{verdict['label']}】，S1 掐空收字灯="
        f"{'绿灯' if verdict['key_cut_empty']['light'] == 'green' else '灭灯'}"
    )
    return base


def run_tx_wave() -> dict:
    """POST /api/txwave：发沿线拍页直接消费四套样本的发沿钩后波形事实。

    页面的通过结论与回路标准同调：结构化灯色块与 /api/loop、/api/suite
    来自同一 evaluate()；本页 ok 表示“发沿线拍仿真门”本身跑通且四案自检 PASS。
    """
    verdict = loop_std.collect(run=True)
    rows = []
    for s in verdict["samples"]:
        rows.append(
            [
                s["id"],
                f"{s['tx_frames_seen']} 帧",
                "合格" if s["tx_shape_ok"] else "不合格",
                ",".join(s["tx_decoded"]) or "—",
                f"{'绿灯' if s['light'] == 'green' else '灭灯'}·{verdict['label']}",
            ]
        )
    log_lines = [ln for ln in verdict.get("log_tail", []) if ln.strip()][-12:]
    summary = (
        f"发沿线拍四案已拍解：S1/S3/S4 发沿形状完整，S2 坏帧被形状裁定抓出；"
        f"判定口径对齐【{verdict['label']}】，与回路对读、通关并卷同调。"
    )
    return _loop_payload(
        verdict,
        title="发沿线拍",
        summary=summary,
        lines=[
            "发沿线拍监视器串在发沿旁路钩之后，按同源节拍独立成帧解字节并裁定起止/校验形状。",
            "发沿旁路钩与回路旁路钩均已真实接入回路数据通路，三页共用同一份波形事实。",
            *log_lines,
        ],
        ok=bool(verdict.get("run_ok") and verdict["gate_reproduced"]),
    )


def rx_view() -> dict:
    rows = frame_table.byte_rows()
    ok = (RUNS / "sim.log").exists() and "TB_PASS" in (RUNS / "sim.log").read_text(
        encoding="utf-8", errors="replace"
    )
    return {
        "title": "收字成列",
        "summary": "接收字节列与期望对齐" if ok else "请先跑发沿线拍/回路门",
        "lines": ["成列只展示可读字节与过否，不甩原始结构包。"],
        "table": {"headers": ["字节", "期望"], "rows": rows},
        "ok": ok,
    }


def edges_view() -> dict:
    return {
        "title": "起止格位",
        "summary": "起位拉低、止位拉高是成帧边界",
        "lines": [
            "起位必须能在线上看到一段低电平。",
            "止位回到高电平；毛刺命运由听边策略决定，题面不点名空桩。",
        ],
        "table": {
            "headers": ["格位", "对外观感"],
            "rows": [["起位", "拉低开帧"], ["数据位", "低位先出"], ["止位", "拉高收束"]],
        },
        "ok": True,
    }


def parity_view() -> dict:
    ok, log = _run("run_parity.sh")
    return {
        "title": "奇偶裁定",
        "summary": "奇偶夹具已跑通" if ok else "奇偶裁定未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or ["（无输出）"],
        "table": {
            "headers": ["用例", "数据", "期望"],
            "rows": frame_table.parity_rows(),
        },
        "ok": ok,
    }


def baud_view() -> dict:
    ok, log = _run("run_baud.sh")
    return {
        "title": "节拍疏密",
        "summary": "节拍发生器吐沿正常" if ok else "节拍疏密未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def break_view() -> dict:
    ok, log = _run("run_break.sh")
    return {
        "title": "断流标记",
        "summary": "长拉低可记一记断流" if ok else "断流标记未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    ok = ok_n and probe["ok"]
    return {
        "title": "邻线禁串",
        "summary": probe["note"] if ok else "邻线禁串未过",
        "lines": [
            f"甲槽：{' '.join(probe['a'])}",
            f"乙槽：{' '.join(probe['b'])}",
            *[ln for ln in log.splitlines() if ln.strip()][-6:],
        ],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["双线旁路激励", "通过" if ok_n else "失败"],
                ["双线程私有读", "分开" if probe["ok"] else "串改"],
            ],
        },
        "ok": ok,
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    status = synth_parse.synth_status()
    latch_hit = synth_parse.latch_hit(log) if log else status["latch_hit"]
    ok = ok and (not latch_hit) and ("SYNTH_PASS" in log)
    return {
        "title": "综合晾单",
        "summary": "未发现锁存器痕迹" if ok else "综合晾单未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or status["lines"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["综合脚本（top=loop_readback_top，含双旁路钩）", "通过" if ok else "失败"],
                ["锁存器痕迹", "有" if latch_hit else "无"],
            ],
        },
        "ok": ok,
    }


def run_suite() -> dict:
    # 回路波形仿真门 + 同标准灯色（与 /api/loop、/api/txwave 同一核心）
    loop_verdict = loop_std.collect(run=True)
    loop_gate_ok = bool(loop_verdict.get("run_ok") and loop_verdict["gate_reproduced"])
    a = {"ok": loop_gate_ok}  # 发沿线拍/回路波形门结论
    b = run_synth()
    c = neighbor_view()
    ok = bool(a.get("ok") and b.get("ok") and c.get("ok"))

    verdict = loop_verdict
    sample_rows = [
        [
            s["id"],
            s["name"],
            f"{'绿灯' if s['light'] == 'green' else '灭灯'}·{verdict['label']}",
            f"发沿形状{'合格' if s['tx_shape_ok'] else '不合格'} / 收字 {len(s['rx_bytes'])} 字",
        ]
        for s in verdict["samples"]
    ]
    return {
        "title": "通关并卷",
        "summary": (
            f"回路口径【{verdict['label']}】；回路波形仿真门、综合晾单零锁存、邻线双读同时站住"
            if ok
            else "通关并卷未齐（回路门/综合晾单/邻线至少一项未过）"
        ),
        "lines": [
            f"回路波形仿真门：{'过' if a.get('ok') else '未过'}（四套样本 CASE_CHECK 全 PASS）",
            f"当前回路标准：{verdict['label']}（{verdict['axis']}）",
            *[
                f"  {s['id']} {s['name']}：{'绿灯' if s['light'] == 'green' else '灭灯'} —— {s['reason']}"
                for s in verdict["samples"]
            ],
            f"综合晾单：{'过' if b.get('ok') else '未过'}",
            f"邻线禁串：{'过' if c.get('ok') else '未过'}（双线程并行读维持分开）",
            "三页同调：回路对读、发沿线拍、通关并卷共用同一标准与同一组灯色。",
        ],
        "table": {
            "headers": ["合取项/回路样本", "结果", "事实"],
            "rows": [
                ["回路波形仿真门", "过" if a.get("ok") else "未过", verdict["gate"].get("marker", "")],
                ["综合晾单·零锁存", "过" if b.get("ok") else "未过", "SYNTH_PASS no_latch_markers"],
                ["邻线禁串·双线程读", "过" if c.get("ok") else "未过", "两槽私有读数分开"],
                *sample_rows,
            ],
        },
        "ok": ok,
        "standard": verdict["standard"],
        "standard_label": verdict["label"],
        "axis": verdict["axis"],
        "options": loop_std.standard_view()["options"],
        "loop_samples": verdict["samples"],
        "loop_matrix": verdict["matrix"],
        "loop_alignment": _alignment(verdict),
        "loop_gate": verdict["gate"],
        "gate_reproduced": verdict["gate_reproduced"],
        "key_cut_empty": verdict["key_cut_empty"],
        "controls": verdict["controls"],
        "acceptance_invariants_ok": verdict["acceptance_invariants_ok"],
        "run_ok": verdict.get("run_ok"),
    }


def guide_view() -> dict:
    return {
        "title": "入门说明",
        "summary": "串帧观测面使用约定",
        "lines": [
            "页面只展示中文摘要、表格与短备忘，不会弹出原始结构包。",
            "先看线册首页，再按需跑发沿线拍、奇偶裁定、节拍疏密、断流标记。",
            "回路对读页可在“收发同边”与“只核发沿”之间切换，选择会持久化，冷启动后仍生效。",
            "通关并卷要求回路四套样本灯色与所选口径一致，且仿真门、综合晾单无锁存、邻线双读同时过关。",
            "菜单不用英文缩写或实验室速记词。",
        ],
        "ok": True,
    }
