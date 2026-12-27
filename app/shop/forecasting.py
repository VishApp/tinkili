"""Fit a small demand model to one SKU. Missing calendar days are never zero sales."""

from dataclasses import dataclass
from math import ceil, fsum


@dataclass(frozen=True)
class Estimate:
    days: int
    sold: int
    target: int | None
    method: str
    checks: int = 0
    error: float | None = None
    baseline: float | None = None

    def quality(self):
        return {
            "method": self.method,
            "days": self.days,
            "checks": self.checks,
            "mae": self.error,
            "baselineMae": self.baseline,
        }


def _mean(series):
    values = [x for x in series if x is not None]
    return sum(values) / len(values)


def _predict(past, method, offset=0):
    if method == "weekday":
        same_day = past[(len(past) + offset) % 7 :: 7]
        if any(x is not None for x in same_day):
            return _mean(same_day)
        return _mean(past)
    level = None
    for value in past:
        if value is not None:
            level = value if level is None else level + method * (value - level)
    return level


def _errors(series, indices, method, window):
    for i in indices:
        if series[i] is None:
            continue
        past = series[:i]
        forecast = _predict(past, method) if method else _mean(past[-window:])
        yield abs(series[i] - forecast)


def fit(series, span, *, lead=0):
    """Use up to 30 calendar slots, oldest first. Last seven dates only score the fitted model."""
    window = 7 if span == 2 else 30
    recent = [x for x in series[-window:] if x is not None]
    if not recent:
        return Estimate(0, 0, None, "none")
    days, sold = len(recent), sum(recent)
    baseline = ceil(round(span * sold / days, 10))
    split = len(series) - 7
    train = [x for x in series[:split] if x is not None]
    holdout = [
        i
        for i in range(split, len(series))
        if series[i] is not None and any(x is not None for x in series[max(0, i - window) : i])
    ]
    checks = len(holdout)
    history = [x for x in series if x is not None]
    if len(train) < 14 or checks < 5:
        return Estimate(days, sold, baseline, "average")
    if len(set(history)) == 1:
        return Estimate(days, sold, baseline, "average", checks, 0, 0)

    first = next(i for i, x in enumerate(series) if x is not None)
    folds = range(first + 7, split)
    method = min(
        ("weekday", 0.2, 0.5, 0.8),
        key=lambda m: fsum(_errors(series, folds, m, window)),
    )
    actual = list(_errors(series, holdout, method, window))
    reference = list(_errors(series, holdout, None, window))
    score = fsum(actual) / checks
    simple = fsum(reference) / checks
    # A single unusual day should not move a whole buying plan.
    wins = sum(a < b for a, b in zip(actual, reference, strict=True))
    if score >= 0.95 * simple or wins <= checks // 2:
        return Estimate(days, sold, baseline, "average", checks, round(simple, 2), round(simple, 2))

    projected = fsum(_predict(series, method, i + lead) for i in range(span))
    return Estimate(
        len(history),
        sum(history),
        ceil(round(projected, 10)),
        "weekday" if method == "weekday" else "recent",
        checks,
        round(score, 2),
        round(simple, 2),
    )
