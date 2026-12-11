import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

// 顶栏横排芯片：避开纹深左栏 / 场序右侧索引 / 热格顶栏步骤条用名
const NAV = [
  ["/", "线册首页"],
  ["/txwave", "发沿线拍"],
  ["/rxbytes", "收字成列"],
  ["/edges", "起止格位"],
  ["/parity", "奇偶裁定"],
  ["/baud", "节拍疏密"],
  ["/break", "断流标记"],
  ["/loop", "回路对读"],
  ["/neighbor", "邻线禁串"],
  ["/synth", "综合晾单"],
  ["/suite", "通关并卷"],
  ["/guide", "入门说明"],
];

const KIND_LABEL = {
  discriminate: "口径对照",
  reverse_control: "反向对照",
  positive_control: "正向对照",
  partial_cut: "部分掐空",
};

function LightDot({ light }) {
  const green = light === "green";
  return (
    <span className={`light ${green ? "green" : "off"}`}>
      <span className="light-dot" />
      {green ? "绿灯" : "灭灯"}
    </span>
  );
}

// 三页同调块：回路对读 / 发沿线拍 / 通关并卷共用同一组样本灯色
function LoopLights({ data }) {
  const samples = data?.loop_samples || [];
  const matrix = data?.loop_matrix || {};
  if (!samples.length) return null;
  const label = data?.standard_label || data?.loop_alignment?.standard_label || "";
  return (
    <div className="loop-block">
      <div className="loop-block-head">
        <span className="std-badge">
          同调口径：{label}
          {data?.axis ? `（${data.axis}）` : ""}
        </span>
        {data?.acceptance_invariants_ok && (
          <span className="chip ok">双标准对照不变量成立</span>
        )}
      </div>
      <div className="table-wrap">
        <table className="loop-table">
          <thead>
            <tr>
              <th>样本</th>
              <th>发沿成帧形状</th>
              <th>发沿线拍解字节</th>
              <th>收字成列</th>
              <th>逐字对齐</th>
              <th>灯色</th>
            </tr>
          </thead>
          <tbody>
            {samples.map((s) => (
              <tr key={s.id} className={`row-${s.light}`}>
                <td>
                  <b>{s.id}</b>
                  <br />
                  <span className="muted">{s.name}</span>
                  <br />
                  <span className="kind-tag">{KIND_LABEL[s.kind] || s.kind}</span>
                </td>
                <td>
                  {s.tx_shape_ok ? (
                    <span className="txt-ok">合格</span>
                  ) : (
                    <span className="txt-bad">不合格</span>
                  )}
                </td>
                <td className="mono">{(s.tx_decoded || []).join(" ") || "—"}</td>
                <td className="mono">
                  {(s.rx_bytes || []).length ? (
                    s.rx_bytes.join(" ")
                  ) : (
                    <span className="txt-bad">空列</span>
                  )}
                </td>
                <td>
                  {s.column_match ? (
                    <span className="txt-ok">逐一吻合</span>
                  ) : (
                    <span className="txt-bad">未吻合</span>
                  )}
                </td>
                <td>
                  <LightDot light={s.light} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="matrix-strip" aria-label="双标准灯色对照">
        {samples.map((s) => {
          const row = matrix[s.key] || {};
          return (
            <div className="matrix-card" key={s.key}>
              <b>
                {s.id} {s.name}
              </b>
              <div className="matrix-lights">
                <span>
                  收发同边 <LightDot light={row.loop_require} />
                </span>
                <span>
                  只核发沿 <LightDot light={row.loop_tx_only} />
                </span>
              </div>
            </div>
          );
        })}
      </div>
      <p className="loop-note">
        同一批钩后波形事实：切换口径后仅灯色判定变化，仿真事实不变；S1 在两套标准下一过一灭，S2 同灭、S3 同绿。
      </p>
    </div>
  );
}

function Panel({ title, data, err, busy, onRefresh, extra, children }) {
  return (
    <section className="panel">
      <div className="panel-tools">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">本项过关</span>}
      {data?.ok === false && <span className="chip bad">本项未过</span>}
      <h2>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}
      {data?.report && <pre className="memo">{data.report}</pre>}
      {data?.table?.headers && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {data.table.headers.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data.table.rows || []).map((row, i) => (
                <tr key={i}>
                  {row.map((cell, j) => (
                    <td key={j}>{cell}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {children}
      {!!data?.log_tail?.length && <pre className="memo">{data.log_tail.join("\n")}</pre>}
    </section>
  );
}

function useUi(path, method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method]);
  return { data, err, busy, load };
}

function Page({ title, path, method = "GET", runLabel }) {
  const { data, err, busy, load } = useUi(path, method);
  return (
    <Panel
      title={title}
      data={data}
      err={err}
      busy={busy}
      onRefresh={method === "GET" ? load : undefined}
      extra={
        method === "POST" ? (
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "执行中…" : runLabel || "执行"}
          </button>
        ) : null
      }
    />
  );
}

// 回路对读页：GET 自动读最新门日志，可复跑四案、可切换验收标准（持久化）
function LoopPage() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState("");

  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await api("/api/loop"));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const runGate = async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await api("/api/loop/run", { method: "POST", body: "{}" }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  };

  const switchStandard = async (key) => {
    setSwitching(key);
    setErr("");
    try {
      setData(await api("/api/loop/standard", { method: "POST", body: JSON.stringify({ standard: key }) }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setSwitching("");
    }
  };

  return (
    <section className="panel">
      <div className="panel-tools loop-tools">
        <button type="button" disabled={busy || !!switching} onClick={runGate}>
          {busy ? "复跑中…" : "复跑四套回路样本"}
        </button>
        <div className="stdswitch" role="group" aria-label="回路验收标准">
          {(data?.options || [
            { key: "loop_require", label: "收发同边" },
            { key: "loop_tx_only", label: "只核发沿" },
          ]).map((opt) => (
            <button
              key={opt.key}
              type="button"
              className={data?.standard === opt.key ? "active" : ""}
              disabled={busy || !!switching}
              onClick={() => switchStandard(opt.key)}
              title={opt.axis || opt.rule || opt.label}
            >
              {switching === opt.key ? "切换中…" : opt.label}
            </button>
          ))}
        </div>
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">回路波形仿真门已复现</span>}
      {data?.ok === false && <span className="chip bad">回路门尚未复现</span>}
      <h2>回路对读</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}
      <LoopLights data={data} />
      {!!data?.log_tail?.length && <pre className="memo">{data.log_tail.join("\n")}</pre>}
    </section>
  );
}

// 发沿线拍页：跑四案拍波，额外渲染与回路页同调的灯色块
function TxWavePage() {
  const { data, err, busy, load } = useUi("/api/txwave", "POST");
  return (
    <>
      <Panel
        title="发沿线拍"
        data={data}
        err={err}
        busy={busy}
        extra={
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "拍波中…" : "跑发沿四案"}
          </button>
        }
      />
      <LoopLights data={data} />
    </>
  );
}

// 通关并卷页：跑合取（回路门+综合+邻线），额外渲染三页同调灯色块
function SuitePage() {
  const { data, err, busy, load } = useUi("/api/suite", "POST");
  return (
    <>
      <Panel
        title="通关并卷"
        data={data}
        err={err}
        busy={busy}
        extra={
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "合卷中…" : "跑通关并卷"}
          </button>
        }
      />
      <LoopLights data={data} />
    </>
  );
}

function Shell({ children }) {
  return (
    <div className="shell">
      <header className="topbrand">
        <h1>串帧</h1>
        <p>异步成帧观测：起止格位、节拍疏密与奇偶裁定合取对拍，页面不展示原始结构包。</p>
      </header>
      <nav className="chipnav">
        {NAV.map(([to, label]) => (
          <NavLink key={to} to={to} end={to === "/"}>
            {label}
          </NavLink>
        ))}
      </nav>
      <main>{children}</main>
    </div>
  );
}

export default function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Page title="线册首页" path="/api/catalog" />} />
        <Route path="/txwave" element={<TxWavePage />} />
        <Route path="/rxbytes" element={<Page title="收字成列" path="/api/rxbytes" />} />
        <Route path="/edges" element={<Page title="起止格位" path="/api/edges" />} />
        <Route
          path="/parity"
          element={<Page title="奇偶裁定" path="/api/parity" method="POST" runLabel="跑奇偶" />}
        />
        <Route
          path="/baud"
          element={<Page title="节拍疏密" path="/api/baud" method="POST" runLabel="跑节拍" />}
        />
        <Route
          path="/break"
          element={<Page title="断流标记" path="/api/break" method="POST" runLabel="跑断流" />}
        />
        <Route path="/loop" element={<LoopPage />} />
        <Route
          path="/neighbor"
          element={<Page title="邻线禁串" path="/api/neighbor" method="POST" runLabel="跑邻线" />}
        />
        <Route
          path="/synth"
          element={<Page title="综合晾单" path="/api/synth" method="POST" runLabel="跑综合" />}
        />
        <Route path="/suite" element={<SuitePage />} />
        <Route path="/guide" element={<Page title="入门说明" path="/api/guide" />} />
      </Routes>
    </Shell>
  );
}
