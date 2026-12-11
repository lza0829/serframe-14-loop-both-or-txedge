"""串帧控制面：只回 title/summary/lines/table/report，禁止把原始结构包甩给页面。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from harness import loop_std, suite

app = FastAPI(title="串帧", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 页面需要的结构化判定字段（均为中文呈现层产物，不是原始结构包）。
_PASSTHROUGH = (
    "standard",
    "standard_label",
    "label",
    "axis",
    "policy_dir",
    "rule",
    "options",
    "state_file",
    "state_updated_at",
    "loop_samples",
    "loop_matrix",
    "loop_alignment",
    "loop_gate",
    "gate",
    "gate_reproduced",
    "key_cut_empty",
    "controls",
    "green_ids",
    "off_ids",
    "acceptance_invariants_ok",
    "run_ok",
    "log_tail",
)


def ui_only(payload: dict) -> dict:
    out: dict[str, Any] = {
        "title": payload.get("title") or "",
        "summary": payload.get("summary") or "",
        "lines": list(payload.get("lines") or []),
    }
    if payload.get("table") is not None:
        out["table"] = payload["table"]
    if payload.get("report"):
        out["report"] = payload["report"]
    if "ok" in payload:
        out["ok"] = bool(payload["ok"])
    for key in _PASSTHROUGH:
        if key in payload:
            out[key] = payload[key]
    return out


@app.get("/api/health")
def health():
    return ui_only(
        {
            "title": "健康",
            "summary": "串帧控制面可用",
            "lines": ["异步成帧观测就绪"],
            "ok": True,
        }
    )


@app.get("/api/catalog")
def api_catalog():
    return ui_only(suite.catalog_view())


@app.post("/api/txwave")
def api_txwave():
    return ui_only(suite.run_tx_wave())


@app.get("/api/rxbytes")
def api_rxbytes():
    return ui_only(suite.rx_view())


@app.get("/api/edges")
def api_edges():
    return ui_only(suite.edges_view())


@app.post("/api/parity")
def api_parity():
    return ui_only(suite.parity_view())


@app.post("/api/baud")
def api_baud():
    return ui_only(suite.baud_view())


@app.post("/api/break")
def api_break():
    return ui_only(suite.break_view())


@app.get("/api/loop")
def api_loop():
    return ui_only(suite.loop_view())


@app.get("/api/loop/standard")
def api_loop_standard_get():
    return ui_only(suite.loop_standard_view())


@app.post("/api/loop/standard")
async def api_loop_standard_set(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw = (body or {}).get("standard") if isinstance(body, dict) else None
    try:
        loop_std.set_standard(raw)
    except ValueError as exc:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=400, content={"summary": str(exc), "ok": False})
    return ui_only(suite.loop_view())


@app.post("/api/loop/run")
def api_loop_run():
    return ui_only(suite.loop_run_view())


@app.post("/api/neighbor")
def api_neighbor():
    return ui_only(suite.neighbor_view())


@app.post("/api/synth")
def api_synth():
    return ui_only(suite.run_synth())


@app.post("/api/suite")
def api_suite():
    return ui_only(suite.run_suite())


@app.get("/api/guide")
def api_guide():
    return ui_only(suite.guide_view())
