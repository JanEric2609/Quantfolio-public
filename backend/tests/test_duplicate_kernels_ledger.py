"""The duplicate-kernel ledger flags a new copy and tolerates the known ones."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_duplicate_kernels.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_duplicate_kernels", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ledger_matches_the_tree():
    module = _load()
    import json

    golden = json.loads(module.GOLDEN.read_text())
    counts: dict[str, int] = {}
    for item in module.scan():
        counts[item] = counts.get(item, 0) + 1
    assert all(v <= golden.get(k, 0) for k, v in counts.items()), "new copy of a shared kernel"


def test_detects_a_redefined_kernel_and_inline_annualisation(tmp_path, monkeypatch):
    module = _load()
    pkg = tmp_path / "lab"
    pkg.mkdir()
    (pkg / "x.py").write_text(
        "import math\n"
        "def max_drawdown(v):\n    return 0\n"
        "def vol(r):\n    return r.std() * math.sqrt(252)\n"
    )
    monkeypatch.setattr(module, "ROOT", tmp_path)
    assert module.scan() == ["def max_drawdown @ lab/x.py", "sqrt-annualisation @ lab/x.py"]
