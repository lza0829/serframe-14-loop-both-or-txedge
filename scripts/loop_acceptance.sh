#!/bin/sh
# 回路对读验收驱动：四套样本复现 + 双标准灯色对照 + 切换/冷启动持久化 + 邻线并行读。
# 可选参数透传给 harness/loop_accept.py，例如：
#   scripts/loop_acceptance.sh --api http://127.0.0.1:13000
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
exec python3 "$ROOT/harness/loop_accept.py" "$@"
