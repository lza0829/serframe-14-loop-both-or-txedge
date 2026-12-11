#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"
RTL="rtl/baud_gen.v rtl/parity_unit.v rtl/uart_tx.v rtl/uart_rx.v rtl/break_watch.v rtl/mid_pulse.v rtl/sticky_err.v rtl/dual_lane.v rtl/batch_lane.v rtl/uart_top.v rtl/tx_edge_hook.v rtl/loop_bypass_hook.v rtl/loop_readback_top.v"
iverilog -g2012 -I rtl -o "$OUT/loop_cases.vvp" $RTL tb/tx_wave_monitor.v tb/tb_uart_loop_cases.v
vvp "$OUT/loop_cases.vvp" | tee "$OUT/loop_gate.log"
grep -q "LOOP_GATE_PASS" "$OUT/loop_gate.log"
if grep -q "LOOP_GATE_FAIL" "$OUT/loop_gate.log"; then
  echo "LOOP_GATE_FAIL marker_present" | tee -a "$OUT/loop_gate.log"
  exit 1
fi
# 四套样本的 CASE_CHECK 必须全部 PASS
if [ "$(grep -c "CASE_CHECK.*check=PASS" "$OUT/loop_gate.log")" = "4" ]; then
  echo "LOOP_GATE_PASS four_cases_checked" | tee -a "$OUT/loop_gate.log"
else
  echo "LOOP_GATE_FAIL case_check_count" | tee -a "$OUT/loop_gate.log"
  exit 1
fi
