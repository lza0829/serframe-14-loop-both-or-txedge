"""回路对读验收的唯一口径核心。

三页同调契约：
- ``/api/loop``（回路对读）、``/api/txwave``（发沿线拍）、``/api/suite``（通关并卷）
  都调用本模块的 ``collect()`` / ``evaluate()``，消费同一份
  ``data/runs/loop_gate.log`` 事实与同一个持久化标准 ``loop_standard.json``。
- 两套标准：
  * ``loop_require`` 收发同边：发沿线拍解出的字节必须与收字成列逐字吻合，
    缺收字（整列空或部分缺）一律判灭；
  * ``loop_tx_only`` 只核发沿：只看发沿成帧波形形状是否合格，
    收字列为空/残缺不判灭；但发沿形状不合格（S2）依然判灭。

标准选择持久化在 ``data/runs/loop_standard.json``，冷启动（新进程/重启服务）
后 ``load_standard()`` 仍读到同一套标准。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
FIX = ROOT / "data" / "fixtures"
POLICIES = ROOT / "policies"
STATE_PATH = RUNS / "loop_standard.json"
GATE_LOG = RUNS / "loop_gate.log"
MANIFEST_PATH = FIX / "loop_cases.json"

REQUIRE = "loop_require"
TX_ONLY = "loop_tx_only"
STANDARD_KEYS = (REQUIRE, TX_ONLY)

# 中文口径 / 政策轴词 -> 标准键，便于 API、CLI 与验收脚本用任意一种说法切换。
ALIASES: dict[str, str] = {
    REQUIRE: REQUIRE,
    "require": REQUIRE,
    "require_rx": REQUIRE,
    "rx_align": REQUIRE,
    "收发同边": REQUIRE,
    "收发对齐": REQUIRE,
    "必须回路对上": REQUIRE,
    "回路对上": REQUIRE,
    "同边": REQUIRE,
    TX_ONLY: TX_ONLY,
    "tx_only": TX_ONLY,
    "tx": TX_ONLY,
    "tx_shape": TX_ONLY,
    "只核发沿": TX_ONLY,
    "只核发送沿": TX_ONLY,
    "只看发沿": TX_ONLY,
    "发沿-only": TX_ONLY,
}

LIGHT_GREEN = "green"
LIGHT_OFF = "off"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def policy_axis(key: str) -> str:
    p = POLICIES / key / "axes.txt"
    try:
        return p.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except Exception:
        return ""


def standard_meta(key: str) -> dict[str, str]:
    manifest = load_manifest()
    meta = manifest["standards"][key]
    return {
        "key": key,
        "label": meta["label"],
        "axis": policy_axis(key) or meta["axis"],
        "policy_dir": meta["policy_dir"],
        "rule": meta["rule"],
    }


def normalize_standard(raw: str | None) -> str:
    if raw is None:
        return REQUIRE
    key = str(raw).strip().lower()
    if key in ALIASES:
        return ALIASES[key]
    # 中文别名不走 lower 映射后的表，再用原串试一次
    if str(raw).strip() in ALIASES:
        return ALIASES[str(raw).strip()]
    raise ValueError(f"未知回路验收标准: {raw!r}；可选 {REQUIRE}/{TX_ONLY}")


def load_standard() -> str:
    """读取持久化标准；状态文件缺失或损坏时回到默认（收发同边）。"""
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return normalize_standard(data.get("standard"))
    except Exception:
        return REQUIRE


def set_standard(raw: str) -> dict[str, Any]:
    key = normalize_standard(raw)
    RUNS.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".json.tmp")
    payload = {
        "standard": key,
        "label": standard_meta(key)["label"],
        "updated_at": _now(),
        "persist": "data/runs/loop_standard.json",
    }
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_PATH)
    return payload


def standard_view() -> dict[str, Any]:
    key = load_standard()
    return {
        "standard": key,
        **standard_meta(key),
        "options": [standard_meta(k) for k in STANDARD_KEYS],
        "state_file": str(STATE_PATH.relative_to(ROOT)),
        "state_updated_at": _state_updated(),
    }


def _state_updated() -> str:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8")).get("updated_at", "")
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# 仿真门日志解析
# ---------------------------------------------------------------------------

_TX_RE = re.compile(
    r"TX_CAPTURE\s+case=(?P<idx>\d+)\s+seq=(?P<seq>\d+)\s+byte=(?P<byte>[0-9A-Fa-f]{2})\s+shape=(?P<shape>[01])"
)
_RX_RE = re.compile(
    r"RX_BYTE\s+case=(?P<idx>\d+)\s+pos=(?P<pos>\d+)\s+byte=(?P<byte>[0-9A-Fa-f]{2})"
)
_BEGIN_RE = re.compile(
    r"LOOP_CASE_BEGIN\s+idx=(?P<idx>\d+)\s+id=(?P<id>S\d+)\s+key=(?P<key>[a-z_]+)"
)
_CHECK_RE = re.compile(
    r"CASE_CHECK\s+idx=(?P<idx>\d+)\s+id=(?P<id>S\d+)\s+"
    r"cap_frames=(?P<cap>\d+)\s+cap_shape_good=(?P<good>\d+)\s+"
    r"rx_bytes=(?P<rx>\d+)\s+check=(?P<check>PASS|FAIL)"
)


def parse_gate_log(text: str | None = None) -> dict[int, dict[str, Any]]:
    if text is None:
        if not GATE_LOG.exists():
            return {}
        text = GATE_LOG.read_text(encoding="utf-8", errors="replace")
    cases: dict[int, dict[str, Any]] = {}

    def bucket(idx: int) -> dict[str, Any]:
        if idx not in cases:
            cases[idx] = {
                "id": f"S{idx + 1}",
                "key": "",
                "captures": [],
                "rx": [],
                "check": None,
            }
        return cases[idx]

    for m in _BEGIN_RE.finditer(text):
        b = bucket(int(m.group("idx")))
        b["id"] = m.group("id")
        b["key"] = m.group("key")
    for m in _TX_RE.finditer(text):
        b = bucket(int(m.group("idx")))
        b["captures"].append(
            {
                "seq": int(m.group("seq")),
                "byte": m.group("byte").upper(),
                "shape_ok": m.group("shape") == "1",
            }
        )
    for m in _RX_RE.finditer(text):
        b = bucket(int(m.group("idx")))
        b["rx"].append(m.group("byte").upper())
    for m in _CHECK_RE.finditer(text):
        b = bucket(int(m.group("idx")))
        b["check"] = {
            "cap_frames": int(m.group("cap")),
            "cap_shape_good": int(m.group("good")),
            "rx_bytes": int(m.group("rx")),
            "ok": m.group("check") == "PASS",
        }
    return cases


def gate_log_status() -> dict[str, Any]:
    if not GATE_LOG.exists():
        return {"exists": False, "pass": False, "ran": False, "marker": ""}
    text = GATE_LOG.read_text(encoding="utf-8", errors="replace")
    passed = "LOOP_GATE_PASS" in text and "LOOP_GATE_FAIL" not in text
    return {
        "exists": True,
        "pass": passed,
        "ran": True,
        "marker": "LOOP_GATE_PASS" if passed else ("LOOP_GATE_FAIL" if "LOOP_GATE_FAIL" in text else "PENDING"),
        "mtime": datetime.fromtimestamp(GATE_LOG.stat().st_mtime, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }


def run_loop_gate() -> tuple[bool, str]:
    """执行 scripts/run_loop_gate.sh（iverilog 四套样本仿真门）。"""
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / "run_loop_gate.sh")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


# ---------------------------------------------------------------------------
# 事实 -> 两套标准下的灯色
# ---------------------------------------------------------------------------

def _evaluate_case(case_def: dict[str, Any], fact: dict[str, Any] | None, standard: str) -> dict[str, Any]:
    tx_expected = [b.upper() for b in case_def["tx_bytes"]]
    captures = (fact or {}).get("captures", [])
    tx_decoded = [c["byte"] for c in captures]
    tx_shape_ok = (
        bool(captures)
        and len(captures) == len(tx_expected)
        and all(c["shape_ok"] for c in captures)
        and tx_decoded == tx_expected
    )
    rx_bytes = list((fact or {}).get("rx", []))
    rx_complete = len(rx_bytes) == len(tx_expected) and rx_bytes == tx_expected
    column_match = rx_bytes == tx_expected  # 成列逐字、按序吻合
    rx_present = bool(rx_bytes)

    if standard == TX_ONLY:
        rule_pass = tx_shape_ok
        if not tx_shape_ok:
            reason = "发沿成帧波形形状不合格（或解字节与激励不符），只核发沿标准仍判灭"
        elif not rx_present:
            reason = "发沿成帧形状合格；收字列为空不影响只核发沿口径，放行"
        elif not column_match:
            reason = "发沿成帧形状合格；收字部分残缺不在只核发沿口径内，放行"
        else:
            reason = "发沿成帧形状合格，收发列亦对齐，放行"
    else:  # loop_require 收发同边
        rule_pass = tx_shape_ok and column_match
        if not tx_shape_ok:
            reason = "发沿成帧形状不合格，收发同边无有效发沿字节可对，判灭"
        elif not rx_present:
            reason = "发沿完整但收字列被掐空，缺少收字逐字吻合，收发同边判灭"
        elif not column_match:
            reason = "发沿字节与收字成列未逐一吻合（部分收字缺失/错位），判灭"
        else:
            reason = "发沿解出字节与收字成列逐字对齐，收发同边放行"

    light = LIGHT_GREEN if rule_pass else LIGHT_OFF
    other = TX_ONLY if standard == REQUIRE else REQUIRE
    other_pass = (tx_shape_ok if other == TX_ONLY else (tx_shape_ok and column_match))
    other_light = LIGHT_GREEN if other_pass else LIGHT_OFF

    return {
        "id": case_def["id"],
        "key": case_def["key"],
        "name": case_def["name"],
        "kind": case_def["kind"],
        "hook": case_def["hook"],
        "tx_expected": tx_expected,
        "tx_decoded": tx_decoded,
        "tx_shape_ok": tx_shape_ok,
        "tx_frames_seen": len(captures),
        "rx_bytes": rx_bytes,
        "rx_present": rx_present,
        "rx_complete": rx_complete,
        "column_match": column_match,
        "standard": standard,
        "pass": rule_pass,
        "light": light,
        "reason": reason,
        "light_under_other_standard": other_light,
        "expected_light": case_def.get("expected_light", {}).get(standard),
        "expected_light_other": case_def.get("expected_light", {}).get(other),
        "fact_check_ok": bool((fact or {}).get("check", {}).get("ok")),
    }


def evaluate(standard: str | None = None, log_text: str | None = None) -> dict[str, Any]:
    """按指定标准（默认持久化标准）评估四套样本，并给出双标准投影矩阵。"""
    key = normalize_standard(standard if standard is not None else load_standard())
    manifest = load_manifest()
    cases = manifest["cases"]
    facts = parse_gate_log(log_text)
    samples = [_evaluate_case(c, facts.get(i), key) for i, c in enumerate(cases)]

    matrix: dict[str, dict[str, str]] = {}
    for i, c in enumerate(cases):
        matrix[c["key"]] = {
            std: _evaluate_case(c, facts.get(i), std)["light"] for std in STANDARD_KEYS
        }

    by_key = {s["key"]: s for s in samples}
    s1 = by_key["cut_rx_empty"]
    s2 = by_key["tx_broken"]
    s3 = by_key["aligned_ok"]
    s4 = by_key["cut_rx_partial"]

    gate = gate_log_status()
    checks_ok = all(bool(facts.get(i, {}).get("check", {}).get("ok")) for i in range(len(cases)))
    reproduced = bool(gate["pass"] and len(facts) == len(cases) and checks_ok)
    # 双标准对照不变量（题面硬性要求）
    contrast_ok = matrix["cut_rx_empty"][REQUIRE] == LIGHT_OFF and matrix["cut_rx_empty"][TX_ONLY] == LIGHT_GREEN
    reverse_ok = matrix["tx_broken"][REQUIRE] == LIGHT_OFF and matrix["tx_broken"][TX_ONLY] == LIGHT_OFF
    positive_ok = matrix["aligned_ok"][REQUIRE] == LIGHT_GREEN and matrix["aligned_ok"][TX_ONLY] == LIGHT_GREEN
    partial_rule_ok = (
        matrix["cut_rx_partial"][REQUIRE] == LIGHT_OFF and matrix["cut_rx_partial"][TX_ONLY] == LIGHT_GREEN
    )
    expected_match = all(s["light"] == s["expected_light"] for s in samples)

    green_ids = [s["id"] for s in samples if s["light"] == LIGHT_GREEN]
    off_ids = [s["id"] for s in samples if s["light"] == LIGHT_OFF]

    return {
        **standard_meta(key),
        "standard": key,
        "state_file": str(STATE_PATH.relative_to(ROOT)),
        "gate": gate,
        "gate_reproduced": reproduced,
        "cases_total": len(cases),
        "cases_reproduced": sum(1 for s in samples if s["tx_frames_seen"] > 0 or s["rx_bytes"]),
        "samples": samples,
        "matrix": matrix,
        "key_cut_empty": {
            "id": "S1",
            "light": s1["light"],
            "pass": s1["pass"],
            "light_require": matrix["cut_rx_empty"][REQUIRE],
            "light_tx_only": matrix["cut_rx_empty"][TX_ONLY],
        },
        "controls": {
            "reverse_tx_broken_both_off": reverse_ok,
            "positive_aligned_both_green": positive_ok,
            "cut_empty_contrast_opposite": contrast_ok,
            "partial_cut_follows_rule": partial_rule_ok,
        },
        "green_ids": green_ids,
        "off_ids": off_ids,
        "expected_lights_match_manifest": expected_match,
        "acceptance_invariants_ok": bool(
            contrast_ok and reverse_ok and positive_ok and partial_rule_ok and expected_match
        ),
    }


def _idx_of(case_id: str) -> int:
    return int(case_id[1:]) - 1


def collect(run: bool = False) -> dict[str, Any]:
    """页面/API 统一入口：可选先跑仿真门，再按持久化标准评估。"""
    log_tail: list[str] = []
    ran_ok = True
    if run:
        ran_ok, log = run_loop_gate()
        log_tail = [ln for ln in log.splitlines() if ln.strip()][-14:]
    verdict = evaluate()
    verdict["run_ok"] = ran_ok if run else verdict["gate"].get("pass", False)
    verdict["log_tail"] = log_tail
    return verdict


# ---------------------------------------------------------------------------
# 供 python -m harness.loop_std 使用的极简 CLI（冷启动/验收脚本）
# ---------------------------------------------------------------------------

def _main(argv: list[str]) -> int:
    if not argv or argv[0] in ("get", "status"):
        print(json.dumps(standard_view(), ensure_ascii=False, indent=2))
        return 0
    if argv[0] == "set" and len(argv) >= 2:
        print(json.dumps(set_standard(argv[1]), ensure_ascii=False, indent=2))
        v = evaluate()
        print(json.dumps({"standard": v["standard"], "matrix": v["matrix"],
                          "invariants_ok": v["acceptance_invariants_ok"]},
                         ensure_ascii=False, indent=2))
        return 0 if v["acceptance_invariants_ok"] else 2
    if argv[0] == "matrix":
        v = evaluate()
        for key, row in v["matrix"].items():
            print(f"{key:18s} require={row[REQUIRE]:5s} tx_only={row[TX_ONLY]:5s}")
        print("invariants_ok=", v["acceptance_invariants_ok"])
        return 0 if v["acceptance_invariants_ok"] else 2
    if argv[0] == "run-gate":
        ok, log = run_loop_gate()
        print(log)
        return 0 if ok else 1
    print("usage: python -m harness.loop_std [get|set <standard>|matrix|run-gate]")
    return 1


if __name__ == "__main__":
    import sys

    raise SystemExit(_main(sys.argv[1:]))
