from app.estimator import estimate_generation


def test_formula_is_transparent_and_correct():
    r = estimate_generation(5.0, 5.2, 0.80, days=30, tariff_per_kwh=8)
    assert r["daily_kwh"] == 20.8            # 5 * 5.2 * 0.8
    assert r["period_kwh"] == 624.0
    assert r["annual_kwh"] == 7592.0
    assert r["savings_period"] == 4992.0
    assert "capacity_kwp x peak_sun_hours x performance_ratio" in r["formula"]
    assert r["assumptions"]


def test_no_tariff_no_savings_claim():
    r = estimate_generation(3.0, 4.5, 0.75)
    assert "savings_period" not in r
    assert r["daily_kwh"] == 10.125
