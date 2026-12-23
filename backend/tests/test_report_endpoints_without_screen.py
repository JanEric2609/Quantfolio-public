import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "report_endpoints_without_screen.py"
_spec = importlib.util.spec_from_file_location("report_endpoints_without_screen", _PATH)
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)


def test_adjacent_call_does_not_donate_its_verb():
    text = (
        'const a = () => api<T>("/api/tax/lots");\n'
        'const b = () => api<T>("/api/tax/lots/seed", { method: "POST" });\n'
    )
    assert report.called_methods("/api/tax/lots", text, set()) == {"get"}


def test_own_method_is_read():
    text = 'api("/api/x", { method: "DELETE", body: JSON.stringify({ a: 1 }) })'
    assert report.called_methods("/api/x", text, set()) == {"delete"}


def test_sibling_literal_path_is_not_a_parameter_call():
    text = 'api("/api/tax/lots/seed-from-activity", { method: "POST" })'
    literals = {"/api/tax/lots/seed-from-activity"}
    assert report.called_methods("/api/tax/lots/{lot_id}", text, literals) == set()


def test_literal_id_and_interpolation_count():
    text = 'api(`/api/v/risk/${name}`); api("/api/v/risk/main")'
    assert report.called_methods("/api/v/risk/{name}", text, set()) == {"get"}


def test_longer_path_does_not_match_short_one():
    text = 'api("/api/market/providers/health")'
    assert report.called_methods("/health", text, set()) == set()


def test_endpoint_screen_ledger_only_shrinks():
    """A new endpoint no page calls fails here (AGENTS.md: wire every backend feature)."""
    assert report.check() == 0


def test_dead_client_functions_are_the_ones_nothing_uses():
    api = (
        "export const usedByPage = () => 1;\n"
        "export async function usedInside() {}\n"
        "export const wrapper = () => usedInside();\n"
        "export const dead = () => 2;\n"
    )
    assert report.dead_clients(api, "usedByPage(); wrapper();") == ["dead"]
