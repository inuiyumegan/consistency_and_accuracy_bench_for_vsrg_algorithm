"""In-process adapter: call the algorithm as a Python module in this process.

A subprocess adapter pays process start-up and IPC cost per chart. When the
algorithm is importable Python, calling it directly is far cheaper -- measured
at roughly 40x on the Daniel benchmark -- so this base class exists as the
in-process counterpart of :class:`cab.adapter.cli.CliAdapter`.

Subclasses only have to locate and import the module (``_load()``) and turn a
model reading into the value the harness consumes (``_infer()``).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional, Union

from cab.adapter.base import BaseAdapter
from cab.parser.osu_parser import Beatmap


class InProcessAdapter(BaseAdapter):
    """Base for adapters that import the algorithm into the worker process.

    Running inside the worker keeps the model resident across charts, so the
    per-chart cost drops to the bare inference call. The trade-off is that a
    crash inside the algorithm takes the worker with it instead of surfacing as
    a rejected chart; the suite already restarts a dead pool, so that is
    acceptable for a benchmark.
    """

    def __init__(self, name: str, scale_type: str = "auto"):
        super().__init__(name=name, scale_type=scale_type)
        self.module: Optional[Any] = None
        #: Import root the worker must prepend to sys.path before rebuilding
        #: this adapter. Set by the registry; None means "already importable".
        self.python_path: Optional[str] = None
        #: Constructor options supplied by the registry, after substitution.
        self._registry_options: dict[str, Any] = {}

    # -- subclass contract ---------------------------------------------------

    def _load(self) -> Any:
        """Import and return the algorithm module from the subclass constructor."""
        raise NotImplementedError

    def _infer(self, path: str) -> float:
        """Run the algorithm on one chart file and return its raw reading."""
        raise NotImplementedError

    def _adjust(self, raw: float) -> float:
        """Convert the raw reading to the value the harness should see.

        Default is the identity; override when the algorithm reports on its own
        scale and the adapter is responsible for the conversion.
        """
        return raw

    def worker_kwargs(self) -> dict:
        """Return the constructor arguments a worker needs to rebuild this.

        Must be picklable. Registry options are carried automatically, so an
        override is only needed for additional or updated constructor state,
        or for adapters constructed directly in Python. These values override
        matching registry options.
        """
        return {}

    def worker_spec(self) -> dict:
        """Everything the worker needs to rebuild this adapter."""
        return {
            "python_path": self.python_path,
            **self._registry_options,
            **self.worker_kwargs(),
        }

    # -- BaseAdapter ---------------------------------------------------------

    def calculate(self, target: Union[Beatmap, str, Path]) -> float:
        from cab.adapter.in_memory import materialize_beatmap_path

        with materialize_beatmap_path(target) as path:
            return float(self._adjust(self._infer(path)))

    # -- helpers for subclasses ---------------------------------------------

    @staticmethod
    def add_to_path(directory: Union[str, Path]) -> None:
        """Make *directory* importable, idempotently."""
        text = str(Path(directory).resolve())
        if text not in sys.path:
            sys.path.insert(0, text)
