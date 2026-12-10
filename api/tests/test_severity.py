import pytest

from app.severity import assess_severity


@pytest.mark.parametrize(
    "label,conf,crit,expected",
    [
        ("clean", 0.95, "standard", "none"),
        ("clean", 0.50, "critical_string", "none"),   # clean never bumps
        ("dust", 0.93, "standard", "low"),
        ("dust", 0.93, "critical_string", "medium"),
        ("dust", 0.65, "standard", "medium"),          # low-confidence bump
        ("dust", 0.65, "critical_string", "high"),     # both bumps
        ("scratch", 0.92, "standard", "medium"),
        ("discoloration", 0.88, "critical_string", "high"),
        ("crack", 0.97, "standard", "high"),
        ("hotspot", 0.97, "critical_string", "critical"),
        ("hotspot", 0.60, "standard", "critical"),
        ("soiling", 0.90, "standard", "low"),          # alias
    ],
)
def test_severity_policy(label, conf, crit, expected):
    result = assess_severity(label, conf, crit)
    assert result["severity"] == expected
    assert result["reasons"] and result["recommended_action"]


def test_unknown_label_rejected():
    with pytest.raises(ValueError):
        assess_severity("banana", 0.9)
