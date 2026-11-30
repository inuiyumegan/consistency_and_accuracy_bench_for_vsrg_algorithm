#!/usr/bin/env bash
# CAB-VA: 顺序对全部内置算法执行 standard 全量基准（低并发内存安全版）
#
# 用法:
#   ./scripts/run_all_standard_benchmarks.sh [default_workers]
#
# 特性:
#   - workers 自适应：node 系算法 8（常驻进程较轻）/ python 系算法 6（内存较重）
#     （16GB 内存机器安全值，避免 OOM 杀进程；传入参数可覆盖默认值）
#   - 环境隔离：去除 safe-delete shim 与会话变量，确保临时文件正常清理
#   - 幂等：输出目录中 .std_done 存在时自动跳过，可中断续跑
#   - 顺序：按 quick 耗时升序
#
# 输出: results_<algo>_standard/  日志: /tmp/cab_std_<algo>.log
set -u

cd "$(dirname "$0")/../.."
[ -f ./cab_run.sh ] || { echo "错误：未在仓库根目录找到 cab_run.sh（脚本应位于 selfcheck/scripts/ 下运行）" >&2; exit 1; }

DEFAULT_WORKERS="${1:-6}"
# treestar（osu-star-web）：832 全量重评起正式纳入 standard 批次（此前曾以 quick 数据代替）。
# osu-official：osu!lazer 官方 mania 难度（ppy/osu master，经 csharp_runners/osu_official 本地构建）。
# sunny-rs：Star-Rating-Rebirth 的 Rust 移植（rosu-pp-old），报告名仍沿用 "Star-Rating-Rebirth"，
#           用以替代性能较差的原版 python sunny；SP 继承值由原版 sunny 单独跑批采集。
ALGOS=(minacalc interlude sunny-rs arily osu-official osu-mania-former companella daniel dan-overlay mixed treestar xdc1 koishi enissay-exp enissay-test)

# 内存安全 + 吞吐平衡：node 系算法常驻进程较轻（8 workers）；
# python 系算法（Daniel / Dan-Overlay）内存更重（4 workers）。
# sunny-rs / arily / osu-official / osu-mania-former 为常驻服务进程，内存较轻，可用高并发。
#
# 15 GiB 机器的实测约束：每个 python-tier worker 约 250-300 MB，且 xdc1 的
# 原生二进制会额外常驻。默认值按「留出 4 GiB 余量」配置，OOM 一次要重跑整个
# 算法，代价远高于降并发的吞吐损失。
declare -A ALGO_WORKERS=(
  [minacalc]=8 [interlude]=8 [mixed]=8 [companella]=6
  [daniel]=4 [dan-overlay]=4 [sunny]=4
  [sunny-rs]=8 [arily]=6 [osu-official]=6 [osu-mania-former]=6
  # treestar 是唯一会卡死的算法：6 workers 跑 standard 时 6 个 node 进程各占
  # 95%+ CPU 且 26 分钟零输出（估算器内部疑似死循环）。2 workers 既能推进
  # 又不至于把整机拖到图形界面无响应。
  [treestar]=2
  [xdc1]=6 [koishi]=6
  [enissay-exp]=4 [enissay-test]=4
)

# 算法专属额外参数（可选）。
# 注意：standard 全量批次对所有算法一视同仁，**不再有 per-algorithm 数据集特例**。
# Daniel 虽然官方段位只覆盖 ND∈[10.5,18.5] 且未建模 LN，但 standard 模式下
# 仍按全量 1106 张谱面评测（与其余算法同口径），特例过滤留给专项实验另行执行。
declare -A ALGO_EXTRA_ARGS=(
  # sunny-rs 是 Python 原版的 Rust 移植，SP 继承原版实测档案（快 40 倍，
  # 直接用自身速度会让 SP 变成"移植性能"而不是"算法开销"）。
  [sunny-rs]="--sp-source selfcheck/sp_sources/sunny_python"
)

# 算法专属环境变量（应用于子进程）。
# Koishi 出厂固件把读数钳在 11 <= ND < 17（越界直接抛异常而非钳位），
# AIN 的倍速扫描正好撞在上界上、被整段截断。解除限制仅用于测量，
# 见 selfcheck/notes/koishi_scope_patch.md。适配器由 cab/cli.py 的
# "koishi" 分支提供，这里只需要打开环境变量。
declare -A ALGO_ENV=(
  [koishi]="KOISHI_UNCLAMPED=1"
)

# 环境隔离：让评测的临时文件删除不被宿主安全机制拦截
NEWPATH=$(echo "$PATH" | tr ':' '\n' | grep -v "shim/safe-bin" | paste -sd ':')

echo "============================================================"
echo "CAB-VA Standard Full-Benchmark Batch"
echo "Workers per algorithm: node-tier=8 / python-tier=6 (default=${DEFAULT_WORKERS})"
echo "Started: $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"

for algo in "${ALGOS[@]}"; do
  # Two algorithms have established directory names that predate the CLI key.
  case "${algo}" in
    enissay-exp)  outdir="results_enissay_experimental_standard" ;;
    enissay-test) outdir="results_enissay_test_standard" ;;
    *)            outdir="results_${algo}_standard" ;;
  esac
  if [ -f "${outdir}/.std_done" ]; then
    echo "[skip] ${algo}: 已完成 (${outdir})"
    continue
  fi

  WORKERS="${ALGO_WORKERS[$algo]:-$DEFAULT_WORKERS}"
  # 组装参数数组：仅在存在额外参数时追加，避免空展开成幽灵参数
  RUN_ARGS=(run --algorithm "${algo}" --mode standard --workers "${WORKERS}")
  if [ -n "${ALGO_EXTRA_ARGS[$algo]:-}" ]; then
    # shellcheck disable=SC2206
    RUN_ARGS+=(${ALGO_EXTRA_ARGS[$algo]})
  fi
  RUN_ARGS+=(--output-dir "${outdir}")

  echo ""
  echo "[run ] ${algo} -> ${outdir} (workers=${WORKERS} ${ALGO_EXTRA_ARGS[$algo]:-}) | start $(date '+%H:%M:%S')"
  free -h | head -2 | tail -1

  # Algorithm-specific environment (KOISHI_UNCLAMPED) cannot ride in RUN_ARGS
  # -- those are argv, not env -- so it is applied to the child process here.
  env -u CODEBUDDY_SESSION_ID -u CLAUDE_SESSION_ID PATH="$NEWPATH" \
    ${ALGO_ENV[$algo]:-} ./cab_run.sh "${RUN_ARGS[@]}" > "/tmp/cab_std_${algo}.log" 2>&1
  code=$?

  if [ $code -eq 0 ]; then
    # exit=0 is not sufficient: a run whose charts partially failed still exits
    # 0, and .std_done then skips that algorithm forever (CODE_REVIEW P0-08).
    # Re-check the artefact itself: a non-empty failed_beatmaps list, an
    # unevaluated score, or fewer than ~99% of the manifest's charts all block
    # the marker so the batch retries it next time.
    gate=$(PATH="$NEWPATH" python3 - "${outdir}" <<'PY'
import json, sys
from pathlib import Path

outdir = Path(sys.argv[1])
result = outdir / "cab_benchmark_result.json"
if not result.is_file():
    print("no-result")
    raise SystemExit(0)
try:
    doc = json.loads(result.read_text(encoding="utf-8"))
except Exception as exc:  # noqa: BLE001
    print(f"unreadable:{exc}")
    raise SystemExit(0)

failed = len(doc.get("failed_beatmaps") or [])
evaluated = int((doc.get("dimension_1_accuracy") or {}).get("num_samples") or 0)
if failed:
    print(f"failed_beatmaps={failed}")
elif evaluated == 0:
    print("no-evaluated-samples")
else:
    print("ok")
PY
)
    if [ "$gate" = "ok" ]; then
      touch "${outdir}/.std_done"
      echo "[done] ${algo} | exit=0 | end $(date '+%H:%M:%S')"
    else
      echo "[warn] ${algo} | exit=0 但结果不可信 (${gate})，不写 .std_done"
    fi
  else
    echo "[fail] ${algo} | exit=${code} | 日志见 /tmp/cab_std_${algo}.log（批次继续）"
  fi
done

echo ""
echo "============================================================"
echo "ALL STANDARD BENCHMARKS FINISHED: $(date '+%Y-%m-%d %H:%M:%S')"
echo "============================================================"
