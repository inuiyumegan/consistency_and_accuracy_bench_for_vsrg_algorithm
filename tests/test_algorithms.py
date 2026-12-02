"""Registry precedence and in-process configuration across spawned workers."""

import multiprocessing as mp
import sys
import textwrap
from pathlib import Path

import pytest

from cab import algorithms
from cab.parser.bench_loader import BenchmarkDataset
from cab.runner.config import BenchConfig
from cab.runner.suite import BenchmarkSuite
from cab.runner.worker import init_worker, run_calc_path_timed


@pytest.mark.parametrize(
    ("use_env", "use_user", "expected"),
    [
        (False, False, "packaged"),
        (True, False, "environment"),
        (False, True, "user"),
        (True, True, "user"),
    ],
)
def test_registry_precedence(tmp_path, monkeypatch, use_env, use_user, expected):
    packaged = tmp_path / "packaged.yaml"
    env = tmp_path / "environment.yaml"
    user = tmp_path / ".config" / "cab" / "algorithms.yaml"
    user.parent.mkdir(parents=True)

    for path, label in [(packaged, "packaged"), (env, "environment"), (user, "user")]:
        path.write_text(
            f"probe:\n  kind: cli\n  cmd: '{label} {{input}}'\n"
            f"{label}-only:\n  kind: cli\n  cmd: '{label} {{input}}'\n",
            encoding="utf-8",
        )
    if not use_user:
        user.unlink()
    monkeypatch.setattr(algorithms, "PACKAGED", packaged)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("CAB_ALGORITHMS", raising=False)
    if use_env:
        monkeypatch.setenv("CAB_ALGORITHMS", str(env))

    entries = algorithms.load_entries()
    assert entries["probe"].cmd == f"{expected} {{input}}"
    assert entries["probe"].source == {
        "packaged": packaged, "environment": env, "user": user,
    }[expected]
    assert "packaged-only" in entries
    assert ("environment-only" in entries) == use_env
    assert ("user-only" in entries) == use_user


@pytest.mark.parametrize(
    ("class_name", "expected"),
    [("RegistryAdapter", 6.75), ("AdjustedAdapter", 9.25)],
)
def test_registry_options_survive_spawn(tmp_path, monkeypatch, class_name, expected):
    """A worker must use the selected model and nested options, not defaults.

    Explicit worker_kwargs can still override options when the adapter has
    updated its constructor state after loading the registry.
    """
    module_name = "cab_registry_test_adapter"
    (tmp_path / f"{module_name}.py").write_text(textwrap.dedent("""\
        from pathlib import Path
        from cab.adapter.in_process import InProcessAdapter

        class RegistryAdapter(InProcessAdapter):
            def __init__(self, scale_type="nd", model_path=None, settings=None):
                super().__init__("registry-test", scale_type)
                self.model_path = model_path
                self.settings = settings or {"offsets": [0.0]}
                self.module = self._load()

            def _load(self):
                return float(Path(self.model_path).read_text()) if self.model_path else 1.0

            def _infer(self, path):
                return self.module + sum(self.settings["offsets"])

        class AdjustedAdapter(RegistryAdapter):
            def worker_kwargs(self):
                return {"settings": {"offsets": [5.0]}}
        """), encoding="utf-8")
    model = tmp_path / "selected.bin"
    model.write_text("4.25", encoding="utf-8")
    chart = tmp_path / "chart.osu"
    chart.write_text("osu file format v14\n", encoding="utf-8")
    registry = tmp_path / "algorithms.yaml"
    registry.write_text(textwrap.dedent(f"""\
        probe:
          kind: in-process
          scale: nd
          python_path: .
          class: {module_name}:{class_name}
          options:
            model_path: "{{adapter_dir}}/selected.bin"
            settings:
              offsets: [2.5]
        """), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(algorithms, "_candidate_files", lambda: [registry])

    try:
        adapter = algorithms.resolve("probe").build()
        assert adapter.calculate(chart) == 6.75
        suite = BenchmarkSuite(
            adapter, BenchConfig.create("quick"), dataset=BenchmarkDataset([]),
        )
        adapter_type, kwargs = suite._get_worker_spec()
        with mp.get_context("spawn").Pool(
            processes=1,
            initializer=init_worker,
            initargs=(adapter_type, kwargs),
        ) as pool:
            reading, _elapsed, error = pool.map_async(
                run_calc_path_timed, [str(chart)],
            ).get(timeout=20)[0]
        assert error is None
        assert reading == expected
    finally:
        sys.modules.pop(module_name, None)
