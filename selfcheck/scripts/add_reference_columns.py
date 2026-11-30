#!/usr/bin/env python3
"""Fill a reference-difficulty table by running five estimators and normalising to ND.

Reads a CSV with `path,name,pattern,subPattern,expected` (the staging-list
format used by `selfcheck/data/todo_bench.csv`), runs **Mixed, xdc1, Dan-Overlay,
Daniel and Companella** on every chart, converts each reading to Numeric
Difficulty (ND), and writes the per-algorithm ND columns plus their arithmetic
mean.

Scale conversions
-----------------
The five algorithms do **not** share a coordinate system, so the raw readings
are not comparable and must not be averaged directly:

| algorithm   | native output            | conversion to ND          |
|-------------|--------------------------|---------------------------|
| Mixed       | already ND               | *(none)*                  |
| Companella  | already ND               | *(none)*                  |
| Daniel      | Daniel scale (Alpha=11.5)| `ND = x - 0.5`           |
| Dan-Overlay | DP (Alpha=11.5)          | `ND = x - 0.5`           |
| xdc1        | points, ~10..100         | `to_dan(points_to_raw(p))`|

The xdc1 conversion is the **official** one shipped by the same author in
`Daniel/src/dan_scale.py` (Daniel v2.x uses XDC1 as its engine, so that file is
the authority for the points -> dan curve). A verbatim copy lives in
`selfcheck/scripts/vendor/xdc1_dan_scale.py` so this script does not depend on
whichever Daniel revision happens to be checked out.

Verification: over the 856-chart CAB-VA standard set the conversion yields
MAE 0.4274 against ground truth (median 0.2448), consistent with CAB-VA's own
PAVA-calibrated ACC MAE of 0.4135 -- i.e. the formula is not merely monotone,
it agrees with the independent calibration.

Output layout
-------------
The input columns (A-E) are preserved; then, in order:

    F reference    arithmetic mean of the five ND values
    G Mixed        )  all of these are ND,
    H xdc1         )  so they are directly
    I Dan-Overlay  )  comparable and their
    J Daniel       )  mean is meaningful
    K Companella   )

Rows where any estimator fails leave that column empty and are excluded from
the mean; `reference` is then the mean of whatever succeeded.

Usage
-----
    PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py --dry-run
    PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py
    PYTHONPATH=. python3 selfcheck/scripts/add_reference_columns.py --limit 5
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "adapters"))

DATA = ROOT / "selfcheck" / "data"
VENDOR = Path(__file__).resolve().parent / "vendor"

#: Column order appended to the CSV (after the five input columns).
OUTPUT_COLUMNS = ("reference", "Mixed", "xdc1", "Dan-Overlay", "Daniel", "Companella")

#: Columns that must already exist in the input.
INPUT_COLUMNS = ("path", "name", "pattern", "subPattern", "expected")


# ---------------------------------------------------------------------------
# xdc1 official conversion (verbatim copy of Daniel/src/dan_scale.py)
# ---------------------------------------------------------------------------

def _load_dan_scale():
    spec = importlib.util.spec_from_file_location(
        "xdc1_dan_scale", VENDOR / "xdc1_dan_scale.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {VENDOR / 'xdc1_dan_scale.py'}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_dan_scale = _load_dan_scale()


def xdc1_points_to_nd(points: float) -> float:
    """Convert an xdc1 `rating` (points) reading to Numeric Difficulty."""
    return float(_dan_scale.to_dan(_dan_scale.points_to_raw(points)))


# ---------------------------------------------------------------------------
# Persistent servers
# ---------------------------------------------------------------------------

class JsonLineServer:
    """A long-lived child process driven over newline-delimited JSON.

    Every estimator here pays a large fixed cost per process start --
    Dan-Overlay launches Wine (~1.5 s) and the Node shims pay Node's start-up
    (~100 ms) -- so one-shot invocation dominates the wall clock on a few
    hundred charts.  One server per estimator amortises that away.

    The protocol is CAB-VA section 6.2 (also what `cab/adapter/cli.py` speaks):

        -> {"id": 1, "file": "/path/to/map.osu"}
        <- {"id": 1, "difficulty": 14.28, "status": "ok"}
        <- {"id": 1, "status": "error", "error": "..."}
    """

    def __init__(self, name: str, argv: List[str], timeout: float = 900.0):
        self.name = name
        self.argv = argv
        self.timeout = timeout
        self._proc: Optional[subprocess.Popen] = None
        self._next_id = 0
        self._stderr_tail: List[str] = []

    # -- lifecycle --------------------------------------------------------

    def start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._proc = subprocess.Popen(
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            start_new_session=True,
        )
        # Drain stderr in the background: a chatty server (Dan-Overlay prints
        # calibration notes) would otherwise fill the pipe and deadlock.
        def _drain(stream) -> None:
            for line in stream:
                self._stderr_tail.append(line.rstrip())
                del self._stderr_tail[:-100]

        threading.Thread(target=_drain, args=(self._proc.stderr,), daemon=True).start()

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
        return False

    # -- request ----------------------------------------------------------

    def query(self, chart: Path) -> "Reading":
        """Ask the server to score one chart."""
        if self._proc is None or self._proc.poll() is not None:
            return Reading(None, f"{self.name} server is not running")

        self._next_id += 1
        req_id = self._next_id
        try:
            assert self._proc.stdin is not None
            self._proc.stdin.write(json.dumps({"id": req_id, "file": str(chart)}) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            self.stop()
            return Reading(None, f"{self.name} stdin closed: {exc}")

        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.stop()
                return Reading(None, f"{self.name} timed out")
            line = self._read_line(remaining)
            if line is None:
                self.stop()
                tail = " | ".join(self._stderr_tail[-3:])
                return Reading(None, f"{self.name} EOF/timeout{(': ' + tail) if tail else ''}")
            try:
                resp = json.loads(line)
            except json.JSONDecodeError:
                continue  # stray non-protocol output
            if resp.get("id") != req_id:
                continue  # stale response from a previous request
            if resp.get("status") != "ok":
                return Reading(None, str(resp.get("error") or "server error")[:200])
            value = resp.get("difficulty")
            if value is None:
                return Reading(None, f"{self.name} returned no difficulty")
            try:
                value = float(value)
            except (TypeError, ValueError):
                return Reading(None, f"{self.name} returned non-numeric {value!r}")
            if not math.isfinite(value):
                return Reading(None, f"{self.name} returned non-finite {value!r}")
            return Reading(value)

    def _read_line(self, timeout: float) -> Optional[str]:
        """Read one line from the server's stdout, or None on timeout/EOF."""
        assert self._proc is not None and self._proc.stdout is not None
        result: List[Optional[str]] = [None]
        done = threading.Event()

        def _reader() -> None:
            try:
                result[0] = self._proc.stdout.readline()
            except (ValueError, OSError):
                result[0] = None
            finally:
                done.set()

        threading.Thread(target=_reader, daemon=True).start()
        if not done.wait(timeout):
            return None
        line = result[0]
        return line.rstrip("\n") if line else None


# ---------------------------------------------------------------------------
# Estimators
# ---------------------------------------------------------------------------

@dataclass
class Reading:
    """One algorithm's raw reading for one chart."""
    raw: Optional[float]
    error: Optional[str] = None


class Runner:
    """Runs the five estimators over persistent servers and returns ND values."""

    def __init__(self, verbose: bool = False, server_mode: bool = True):
        self.verbose = verbose
        self.server_mode = server_mode
        self._node_cli = ROOT / "cab" / "adapter" / "node_runners" / "estimator_cli.mjs"
        self._dan_overlay_cli = ROOT / "cab" / "adapter" / "dan_overlay_cli.py"
        self._xdc1_bin = ROOT / "test_algorithms" / "xdc1" / "xdc1"
        self._daniel_dir = ROOT / "test_algorithms" / "Daniel"
        self._daniel_adapter = None
        self._servers: Dict[str, JsonLineServer] = {}

    # -- helpers ---------------------------------------------------------

    def _say(self, msg: str) -> None:
        if self.verbose:
            print(msg, file=sys.stderr)

    @staticmethod
    def _parse_float(stdout: str) -> Optional[float]:
        """First finite float found in stdout (adapters print a bare number)."""
        for token in (stdout or "").replace("\n", " ").split():
            try:
                value = float(token)
            except ValueError:
                continue
            if math.isfinite(value):
                return value
        return None

    # -- server management ------------------------------------------------

    def _server(self, name: str, argv: List[str]) -> JsonLineServer:
        server = self._servers.get(name)
        if server is None:
            server = JsonLineServer(name, argv)
            server.start()
            self._servers[name] = server
            self._say(f"  [start] {name} server")
        return server

    def close(self) -> None:
        for name, server in self._servers.items():
            self._say(f"  [stop] {name} server")
            server.stop()
        self._servers.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    # -- individual estimators -------------------------------------------

    def run_node(self, algo: str, chart: Path) -> Reading:
        if self.server_mode:
            server = self._server(
                f"node:{algo}",
                ["node", str(self._node_cli), "--algo", algo, "--server"],
            )
            return server.query(chart)
        cmd = ["node", str(self._node_cli), "--algo", algo, "--file", str(chart)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return Reading(None, "timeout")
        if proc.returncode != 0:
            return Reading(None, f"exit {proc.returncode}: {(proc.stderr or '')[:200]}")
        value = self._parse_float(proc.stdout)
        return Reading(value) if value is not None else Reading(None, "no numeric output")

    def run_xdc1(self, chart: Path) -> Reading:
        if not self._xdc1_bin.exists():
            return Reading(None, f"xdc1 binary missing: {self._xdc1_bin}")
        try:
            proc = subprocess.run(
                [str(self._xdc1_bin), str(chart)],
                capture_output=True, text=True, timeout=300,
            )
        except subprocess.TimeoutExpired:
            return Reading(None, "timeout")
        if proc.returncode != 0:
            return Reading(None, f"exit {proc.returncode}: {(proc.stderr or '')[:200]}")
        # xdc1 prints a JSON object; pull "rating" out of it.
        try:
            payload = json.loads(proc.stdout)
            if "rating" in payload:
                return Reading(float(payload["rating"]))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        value = self._parse_float(proc.stdout)
        return Reading(value) if value is not None else Reading(None, "no rating in output")

    def run_dan_overlay(self, chart: Path) -> Reading:
        if self.server_mode:
            server = self._server(
                "dan-overlay",
                [sys.executable, str(self._dan_overlay_cli), "--server"],
            )
            return server.query(chart)
        try:
            proc = subprocess.run(
                [sys.executable, str(self._dan_overlay_cli), str(chart)],
                capture_output=True, text=True, timeout=600, cwd=str(ROOT),
            )
        except subprocess.TimeoutExpired:
            return Reading(None, "timeout")
        if proc.returncode != 0:
            return Reading(None, f"exit {proc.returncode}: {(proc.stderr or '')[:200]}")
        value = self._parse_float(proc.stdout)
        return Reading(value) if value is not None else Reading(None, "no numeric output")

    def run_daniel(self, chart: Path) -> Reading:
        if self._daniel_adapter is None:
            from daniel_adapter.daniel import DanielAdapter

            self._daniel_adapter = DanielAdapter(
                daniel_root=str(self._daniel_dir), scale_type="daniel"
            )
        try:
            return Reading(float(self._daniel_adapter.calculate(str(chart))))
        except Exception as exc:  # noqa: BLE001 - adapters raise anything
            return Reading(None, str(exc)[:200])

    # -- composite -------------------------------------------------------

    def evaluate(self, chart: Path) -> Dict[str, Optional[float]]:
        """Return {algorithm: ND value} for one chart."""
        raw = {
            "Mixed": self.run_node("mixed", chart),
            "Companella": self.run_node("companella", chart),
            "xdc1": self.run_xdc1(chart),
            "Dan-Overlay": self.run_dan_overlay(chart),
            "Daniel": self.run_daniel(chart),
        }

        nd: Dict[str, Optional[float]] = {}
        for name, reading in raw.items():
            if reading.raw is None:
                self._say(f"    [fail] {name}: {reading.error}")
                nd[name] = None
                continue
            if name in ("Mixed", "Companella"):
                nd[name] = round(float(reading.raw), 4)
            elif name in ("Daniel", "Dan-Overlay"):
                # Both live on the Daniel scale (Alpha = 11.5); ND = daniel - 0.5.
                nd[name] = round(float(reading.raw) - 0.5, 4)
            elif name == "xdc1":
                nd[name] = round(xdc1_points_to_nd(float(reading.raw)), 4)
        return nd


# ---------------------------------------------------------------------------
# CSV plumbing
# ---------------------------------------------------------------------------

def read_rows(csv_path: Path) -> List[dict]:
    with csv_path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        fieldnames = reader.fieldnames or []
        missing = [c for c in INPUT_COLUMNS if c not in fieldnames]
        if missing:
            raise ValueError(f"{csv_path}: missing input column(s) {missing}")
        return list(reader)


def write_rows(csv_path: Path, rows: List[dict]) -> None:
    """Write with UTF-8 BOM + CRLF, matching the dataset convention."""
    fieldnames = list(INPUT_COLUMNS) + list(OUTPUT_COLUMNS)
    buffer = []
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def fmt(value: Optional[float]) -> str:
    return "" if value is None else f"{value:.4f}"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Add reference ND columns to a chart CSV.")
    ap.add_argument("--csv", default=str(ROOT / "selfcheck" / "data" / "todo_bench.csv"))
    ap.add_argument("--limit", type=int, default=0, help="only process the first N rows (0 = all)")
    ap.add_argument("--dry-run", action="store_true", help="print a preview, do not write")
    ap.add_argument("--no-server", action="store_true",
                    help="spawn one process per chart instead of keeping servers alive "
                         "(much slower: Dan-Overlay pays Wine start-up every time)")
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args(argv)

    csv_path = Path(args.csv)
    if not csv_path.exists():
        print(f"error: CSV not found: {csv_path}", file=sys.stderr)
        return 2

    rows = read_rows(csv_path)
    if args.limit:
        rows = rows[: args.limit]
    print(f"charts : {len(rows)}")
    print(f"csv    : {csv_path}")

    missing_files = 0
    failures: Dict[str, int] = {name: 0 for name in OUTPUT_COLUMNS[1:]}
    started = time.monotonic()

    with Runner(verbose=args.verbose, server_mode=not args.no_server) as runner:
        for index, row in enumerate(rows, start=1):
            chart = ROOT / "samples" / "4k" / row["path"]
            if not chart.exists():
                print(f"  [{index}/{len(rows)}] MISSING FILE: {row['path']}", file=sys.stderr)
                missing_files += 1
                for name in OUTPUT_COLUMNS[1:]:
                    row[name] = ""
                row["reference"] = ""
                continue

            if args.verbose or index % 10 == 0 or index == len(rows):
                elapsed = time.monotonic() - started
                rate = elapsed / index
                eta = rate * (len(rows) - index)
                print(f"  [{index}/{len(rows)}] {Path(row['path']).name[:50]}"
                      f"  ({elapsed:.0f}s, eta {eta:.0f}s)", flush=True)

            nd = runner.evaluate(chart)
            values = []
            for name in OUTPUT_COLUMNS[1:]:
                value = nd.get(name)
                row[name] = fmt(value)
                if value is None:
                    failures[name] += 1
                else:
                    values.append(value)
            row["reference"] = fmt(sum(values) / len(values)) if values else ""

    print()
    print(f"missing charts : {missing_files}")
    for name, count in failures.items():
        print(f"  {name:14s} failed: {count}")

    if args.dry_run:
        print()
        print("dry run -- preview of the first 5 rows:")
        for row in rows[:5]:
            print("  " + " | ".join(
                f"{row.get(c, ''):>10s}" if c != "path" else Path(row["path"]).name[:30]
                for c in INPUT_COLUMNS + OUTPUT_COLUMNS
            ))
        return 0

    write_rows(csv_path, rows)
    print()
    print(f"written: {csv_path}")
    print(f"columns: {', '.join(OUTPUT_COLUMNS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())