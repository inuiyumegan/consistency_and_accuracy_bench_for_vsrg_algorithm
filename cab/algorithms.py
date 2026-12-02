"""Algorithm registry: map a short name to a ready-to-use adapter.

The benchmark core knows exactly two adapter *shapes* -- a subprocess driven
over the CLI protocol (`CliAdapter`) and an importable Python module running in
the worker process (`InProcessAdapter`). Everything else about a specific
algorithm (where its binary lives, how it is invoked, what scale it reports on)
belongs in a registry entry, not in this package.

Entries are looked up in three places, later ones winning:

1. `cab/algorithms.yaml` shipped with the package (a template with no entries),
2. `$CAB_ALGORITHMS` if set (a path to another YAML file),
3. `~/.config/cab/algorithms.yaml` (per-user additions).

A file is a mapping of name to entry:

```yaml
daniel:
  kind: in-process
  class: daniel.daniel:DanielAdapter     # importable module:ClassName
  scale: daniel
  python_path: selfcheck/adapters       # prepended to sys.path
  options:                              # forwarded to the constructor
    daniel_root: test_algorithms/Daniel

treestar:
  kind: cli
  cmd: "node {adapter_dir}/node_runners/estimator_cli.mjs --algo treestar --file {input}"
  server_cmd: "node {adapter_dir}/node_runners/estimator_cli.mjs --algo treestar --server"
  scale: non-nd
```

Placeholders substituted before the command is used:

- `{input}` -- the chart path (CLI entries only),
- `{repo}` -- the benchmark repository root,
- `{adapter_dir}` -- the directory holding the YAML file.
"""

from __future__ import annotations

import os
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from cab.adapter.base import BaseAdapter
from cab.adapter.cli import CliAdapter
from cab.adapter.in_process import InProcessAdapter

ROOT = Path(__file__).resolve().parent.parent
PACKAGED = Path(__file__).resolve().parent / "algorithms.yaml"

try:  # PyYAML is optional: the packaged template may be the only YAML ever read
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - exercised only without PyYAML
    yaml = None


@dataclass
class Entry:
    """One registry entry, already resolved into absolute paths."""

    name: str
    kind: str                       # "cli" | "in-process"
    scale: str = "auto"
    cmd: Optional[str] = None
    server_cmd: Optional[str] = None
    overhead_probe_cmd: Optional[str] = None
    timeout_seconds: float = 120.0
    class_path: Optional[str] = None
    python_path: Optional[str] = None
    options: Dict[str, Any] = field(default_factory=dict)
    source: Optional[Path] = None

    def substitute(self, text: Optional[str]) -> Optional[str]:
        if text is None:
            return None
        base = self.source.parent if self.source else ROOT
        return (
            text.replace("{repo}", str(ROOT))
            .replace("{adapter_dir}", str(base))
        )

    def _substitute_deep(self, value: Any) -> Any:
        """Apply :meth:`substitute` through nested lists/dicts in options."""
        if isinstance(value, str):
            return self.substitute(value)
        if isinstance(value, list):
            return [self._substitute_deep(item) for item in value]
        if isinstance(value, dict):
            return {k: self._substitute_deep(v) for k, v in value.items()}
        return value

    def build(self) -> BaseAdapter:
        """Construct the adapter this entry describes."""
        if self.kind == "cli":
            if not self.cmd:
                raise ValueError(f"{self.name}: a cli entry needs 'cmd'")
            return CliAdapter(
                name=self.name,
                cmd_template=self.substitute(self.cmd),
                scale_type=self.scale,
                timeout_seconds=self.timeout_seconds,
                server_cmd=self.substitute(self.server_cmd),
                overhead_probe_cmd=self.substitute(self.overhead_probe_cmd),
            )
        if self.kind == "in-process":
            if not self.class_path:
                raise ValueError(f"{self.name}: an in-process entry needs 'class'")
            resolved_path = None
            if self.python_path:
                resolved_path = str((self.source.parent if self.source else ROOT) / self.python_path)
                InProcessAdapter.add_to_path(resolved_path)
            module_name, _, class_name = self.class_path.partition(":")
            import importlib

            cls = getattr(importlib.import_module(module_name), class_name)
            options = self._substitute_deep(self.options)
            # Constructors may consume or mutate nested options. Keep the
            # original values so spawned workers use the same configuration.
            worker_options = deepcopy(options)
            adapter = cls(scale_type=self.scale, **options)
            adapter._registry_options = worker_options  # type: ignore[attr-defined]
            # The worker process is forked from a fresh interpreter and does not
            # inherit this process's sys.path, so the import root has to travel
            # with the adapter.
            adapter.python_path = resolved_path  # type: ignore[attr-defined]
            return adapter
        raise ValueError(f"{self.name}: unknown kind {self.kind!r}")


def _candidate_files() -> List[Path]:
    files: List[Path] = [PACKAGED]
    env = os.environ.get("CAB_ALGORITHMS")
    if env:
        files.append(Path(env).expanduser())
    files.append(Path.home() / ".config" / "cab" / "algorithms.yaml")
    return files


def load_entries() -> Dict[str, Entry]:
    """Read every registry file that exists, later files overriding earlier."""
    if yaml is None:
        return {}
    merged: Dict[str, Entry] = {}
    for path in _candidate_files():
        if not path.is_file():
            continue
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001 - a broken user file must not brick the CLI
            continue
        if not isinstance(doc, dict):
            continue
        for name, payload in doc.items():
            if not isinstance(payload, dict):
                continue
            payload = dict(payload)
            merged[str(name)] = Entry(
                name=str(name),
                kind=str(payload.get("kind", "cli")),
                scale=str(payload.get("scale", "auto")),
                cmd=payload.get("cmd"),
                server_cmd=payload.get("server_cmd"),
                overhead_probe_cmd=payload.get("overhead_probe_cmd"),
                timeout_seconds=float(payload.get("timeout_seconds", 120.0)),
                class_path=payload.get("class"),
                python_path=payload.get("python_path"),
                options=payload.get("options") or {},
                source=path,
            )
    return merged


def resolve(name: str) -> Optional[Entry]:
    return load_entries().get(name.lower().replace("_", "-"))


def names() -> List[str]:
    return sorted(load_entries())
