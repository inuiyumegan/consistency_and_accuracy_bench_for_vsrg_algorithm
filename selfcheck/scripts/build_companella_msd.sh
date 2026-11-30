#!/usr/bin/env bash
# Build Companella's official MSD calculator (MinaCalc 5.15) for Linux.
#
# Why this exists: the Companella entry is scored with the MSD numbers that
# Companella itself uses, and Companella ships its own MinaCalc binding
# (CompanellaTools/msd-calculator, minacalc-rs -> official C++ MinaCalc, version
# 515) rather than any of the WebAssembly builds that Leo_Black's JS analyser
# bundles. In the JS version registry 515 corresponds to "0.74.0", so the JS
# fallback path pins etternaVersion: '0.74.0' to match.
#
# The official app itself (Companella/*.csproj) is OutputType=WinExe with
# net8.0-windows + WinForms, so it cannot run on Linux. The MSD calculator can,
# and that is the only part CAB needs from the official tree.
#
# Output (git-ignored, since test_algorithms/ is):
#   test_algorithms/companella/CompanellaTools/msd-calculator/target/release/msd-calculator-515
#
# Usage:
#   selfcheck/scripts/build_companella_msd.sh
set -euo pipefail

cd "$(dirname "$0")/../.."
DEST="test_algorithms/companella"
REPO="https://github.com/leyna64/companella.git"   # formerly Leinadix/companella

if [ ! -d "$DEST/.git" ]; then
  echo "[clone] $REPO -> $DEST"
  git clone --depth 1 "$REPO" "$DEST"
fi

cd "$DEST"
# minacalc-rs vendors the official C++ MinaCalc as a submodule; without it the
# Rust crate cannot compile ("Must match the version used by minacalc-rs").
git submodule update --init --recursive --depth 1

cd CompanellaTools/msd-calculator
echo "[build] cargo build --release"
cargo build --release

BIN="target/release/msd-calculator-515"
[ -x "$BIN" ] || { echo "build finished but $BIN is missing" >&2; exit 1; }
echo "[ok] $(cd "$(dirname "$BIN")" && pwd)/$(basename "$BIN")"
"$BIN" --version || true
