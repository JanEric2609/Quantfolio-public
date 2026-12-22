"""The gates find a strong planted edge more often than no edge (roadmap L-E7)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import planted_signal_control as control


def test_every_gate_adopts_a_strong_edge_more_than_noise():
    result = control.run(60, levels=(0.0, 4.0))
    for gate, by_level in result.items():
        assert by_level[0.0]["adopted"] <= 0.1, gate
        assert by_level[4.0]["adopted"] >= by_level[0.0]["adopted"], gate
    assert result["desk cell (100 trades)"][4.0]["adopted"] > 0.5
    assert "desk cell (100 trades)" in control.render(result)
