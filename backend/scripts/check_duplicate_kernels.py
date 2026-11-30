"""Ledger of re-implemented calculation kernels (shared-core plan, 2026-11-30).

One calculation, one implementation. Two things are counted, and the count may
only shrink, like the import-cycle and broad-except ledgers:

* a function *named* like a shared kernel (``max_drawdown``, ``sharpe_ratio``,
  ``rsi``, ``ema``, ``atr``, ``cagr`` ...) defined outside the module that owns it;
* an inline annualisation, ``sqrt(252)`` or ``sqrt(TRADING_DAYS...)``, outside
  the kernels (a new copy of the volatility / Sharpe formula).

    python scripts/check_duplicate_kernels.py              # check against the golden
    python scripts/check_duplicate_kernels.py --regenerate # after removing copies

A new entry fails the check: call the kernel (``foundation/quant_metrics.py``,
``foundation/technical.py``, ``foundation/broker_fees.py``) or, when the variant
is deliberate, say why in the PR and regenerate.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"
GOLDEN = Path(__file__).with_name("duplicate_kernels_golden.json")

# name -> modules that own it (relative to app/)
KERNELS: dict[str, set[str]] = {
    "max_drawdown": {"foundation/quant_metrics.py"},
    "current_drawdown": {"foundation/quant_metrics.py"},
    "sharpe_ratio": {"foundation/quant_metrics.py"},
    "sortino_ratio": {"foundation/quant_metrics.py"},
    "annualised_volatility": {"foundation/quant_metrics.py"},
    "cagr": {"foundation/quant_metrics.py"},
    "rsi": {"foundation/technical.py"},
    "rsi_series": {"foundation/technical.py"},
    "ema": {"foundation/technical.py"},
    "atr": {"foundation/technical.py"},
    "bollinger": {"foundation/technical.py"},
    "bollinger_series": {"foundation/technical.py"},
}
ANNUALISERS = {"TRADING_DAYS", "TRADING_DAYS_PER_YEAR"}
KERNEL_FILES = {"foundation/quant_metrics.py", "foundation/technical.py"}


def _inline_annualisation(node: ast.Call) -> bool:
    f = node.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    if name != "sqrt" or len(node.args) != 1:
        return False
    arg = node.args[0]
    if isinstance(arg, ast.Constant):
        return arg.value in (252, 252.0)
    return isinstance(arg, ast.Name) and arg.id in ANNUALISERS


def scan() -> list[str]:
    found: list[str] = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                owners = KERNELS.get(node.name)
                if owners is not None and rel not in owners:
                    found.append(f"def {node.name} @ {rel}")
            elif isinstance(node, ast.Call) and rel not in KERNEL_FILES and _inline_annualisation(node):
                found.append(f"sqrt-annualisation @ {rel}")
    return sorted(found)


def main() -> int:
    found = scan()
    counts: dict[str, int] = {}
    for item in found:
        counts[item] = counts.get(item, 0) + 1
    if "--regenerate" in sys.argv:
        GOLDEN.write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n")
        print(f"wrote {len(counts)} entries ({len(found)} copies)")
        return 0
    golden: dict[str, int] = json.loads(GOLDEN.read_text())
    new = {k: v for k, v in counts.items() if v > golden.get(k, 0)}
    if new:
        print("New copies of a shared calculation (use the kernel, or regenerate with a reason):")
        for k, v in sorted(new.items()):
            print(f"  {k}: {v} (allowed {golden.get(k, 0)})")
        return 1
    shrunk = {k for k in golden if counts.get(k, 0) < golden[k]}
    if shrunk:
        print(f"Note: {len(shrunk)} entries shrank; run with --regenerate to lock the gain in.")
    print(f"OK: no new duplicate kernels ({len(found)} known copies).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
