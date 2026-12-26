from copy import deepcopy
from math import ceil
from random import Random
from statistics import mean

import pytest

from app.reports.answers import answer
from app.shop import domain
from app.shop.forecasting import fit

DAY = "2027-01-03"


def history(values):
    shop = domain.start(True, DAY)
    shop["days"] = {
        domain.day_after(DAY, i - len(values)): dict(domain.daily(), units={"milk": value})
        for i, value in enumerate(values)
        if value is not None
    }
    return shop


@pytest.mark.parametrize(("span", "length"), [(1, 30), (2, 7), (7, 30), (30, 30)])
def test_constant_history_preserves_existing_contract_and_validates(span, length):
    shop = history([12] * 30)
    pack = shop["products"]["milk"]
    assert domain.forecast(shop, pack, DAY, span) == (length, 12 * length, 12 * span)
    result = domain.estimate(shop, pack, DAY, span)
    assert result.method == "average" and result.checks == 7 and result.error == 0


def test_missing_days_stockouts_and_future_input_do_not_become_zeroes():
    shop = history([200, None, 20, 0, 6, 50, 6])
    pack = shop["products"]["milk"]
    pack["firstFull"] = domain.day_after(DAY, -6)
    pack["gaps"] = [domain.day_after(DAY, -5), domain.day_after(DAY, -2)]
    for dt in (DAY, domain.day_after(DAY, 1)):
        shop["days"][dt] = dict(domain.daily(), units={"milk": 1000})
    result = domain.estimate(shop, pack, DAY, 2)
    assert (result.days, result.sold, result.target) == (3, 12, 8)
    assert result.method == "average" and result.checks == 0 and result.error is None
    pack["outOn"] = domain.day_after(DAY, -4)
    assert domain.estimate(shop, pack, DAY, 2).target is None


def test_recorded_zero_is_distinct_from_unknown():
    assert fit([None] * 30, 30).method == "none"
    assert fit([None] * 30, 30).target is None
    assert fit([None] * 29 + [0], 30).target == 0
    assert fit([5] * 23 + [None] * 7, 2).target is None
    assert fit([5] * 14 + [None] * 9 + [5] * 7, 2).checks == 6


def test_weekday_and_recent_demand_learn_different_behaviour():
    weekly = [(i % 7 + 1) * 2 for i in range(30)]
    result = fit(weekly, 2)
    assert (result.method, result.target, result.days) == ("weekday", 14, 30)
    assert result.error == 0 and result.baseline > 3
    rising = fit(list(range(1, 31)), 7)
    assert rising.method == "recent" and rising.target > 190
    assert 0 < rising.error < rising.baseline
    # The training period is weekly, but those patterns vanish in the holdout.
    assert fit(weekly[:23] + [8] * 7, 7).method == "average"


def test_validation_is_rolling_and_fits_never_see_the_target_day():
    weekly = [(i % 7 + 1) * 2 for i in range(30)]
    weekly[-1] += 7
    result = fit(weekly, 7)
    assert result.method == "weekday"
    assert result.error == 1  # Only the final prediction missed, by 7 units.
    expected = mean(abs(weekly[i] - mean(weekly[:i])) for i in range(23, 30))
    assert result.baseline == round(expected, 2)


def test_restock_and_inventory_show_the_same_inputs_without_mutating_shop():
    shop = history([(i % 7 + 1) * 2 for i in range(30)])
    shop["products"]["milk"]["reserved"] = 2
    original = deepcopy(shop)
    spec = dict(item="milk", period="week")
    restock = answer(shop, dict(topic="restock", **spec), DAY)
    inventory = answer(shop, dict(topic="inventory", **spec), DAY)
    point = restock["insight"]["series"][0]
    row = inventory["stockRows"][0]
    assert point["value"] == row["buy"] == 56 - (9 - 2)
    assert restock["insight"]["quality"] == [row["forecast"]]
    assert row["forecast"]["method"] == "weekday"
    assert shop == original


def test_walk_forward_comparison_on_unseen_synthetic_dates():
    rng = Random(27)
    cases = {
        "constant": [12] * 90,
        "weekly": [(i % 7 + 1) * 2 for i in range(90)],
        "growing": [i // 3 + 2 for i in range(90)],
        "noisy": [rng.randrange(2, 21) for _ in range(90)],
        "reversal": [i if i < 50 else 100 - i for i in range(90)],
    }
    print("Synthetic fixtures only. Outer walk-forward MAE in units per forecast horizon.")
    for name, series in cases.items():
        for horizon in (1, 2, 7, 30):
            errors, baseline = [], []
            for i in range(30, len(series) - horizon + 1):
                past = series[i - 30 : i]
                result = fit(past, horizon)
                actual = sum(series[i : i + horizon])
                old = ceil(horizon * mean(past[-7:] if horizon == 2 else past))
                errors.append(abs(result.target - actual))
                baseline.append(abs(old - actual))
            print(
                f"{name:9} horizon={horizon:2} origins={len(errors):2} "
                f"selected={mean(errors):6.2f} average={mean(baseline):6.2f}"
            )
            if name == "constant":
                assert errors == baseline == [0] * len(errors)
            if name == "weekly":
                assert not sum(errors) and sum(baseline) > 0
