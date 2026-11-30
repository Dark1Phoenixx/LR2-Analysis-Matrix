"""Calculate descriptive statistics for the selected matrix runs."""

import numpy as np
import pandas as pd


def analyze(records):
    if not records:
        return {
            "runs": 0,
            "elements": 0,
            "positive": 0,
            "share": None,
            "mean_positive": None,
            "groups": [],
        }
    frame = pd.DataFrame.from_records(records)
    frame["elements"] = frame["rows"] * frame["columns"]
    elements = int(frame["elements"].sum())
    positive = int(frame["positive_count"].sum())
    grouped = frame.groupby(["rows", "columns"], as_index=False).agg(
        runs=("positive_count", "size"),
        positive=("positive_count", "sum"),
        elements=("elements", "sum"),
    )
    grouped["share"] = grouped["positive"] * 100 / grouped["elements"]
    return {
        "runs": len(frame),
        "elements": elements,
        "positive": positive,
        "share": round(100 * positive / elements, 2),
        "mean_positive": round(float(frame["positive_count"].mean()), 2),
        "groups": grouped.round({"share": 2}).to_dict("records"),
    }


def estimate_positive(records, rows, columns):
    """Fit a linear model by total size and check it on the largest known size."""
    by_size = {}
    for record in records:
        total = record["rows"] * record["columns"]
        by_size.setdefault(total, []).append(record["positive_count"])
    if len(by_size) < 3:
        return None

    sizes = np.array(sorted(by_size))
    means = np.array([np.mean(by_size[size]) for size in sizes])

    def fit(x, y):
        centered = x - x.mean()
        slope = np.dot(centered, y - y.mean()) / np.dot(centered, centered)
        return slope, y.mean() - slope * x.mean()

    slope, intercept = fit(sizes[:-1], means[:-1])
    validation_size = int(sizes[-1])
    validation_guess = float(np.clip(slope * validation_size + intercept, 0, validation_size))
    slope, intercept = fit(sizes, means)
    target = rows * columns
    forecast = float(np.clip(slope * target + intercept, 0, target))
    return {
        "rows": rows,
        "columns": columns,
        "distinct_sizes": len(sizes),
        "positive_estimate": round(forecast, 2),
        "validation_size": validation_size,
        "validation_absolute_error": round(abs(validation_guess - float(means[-1])), 2),
        "extrapolation": bool(target < sizes[0] or target > sizes[-1]),
    }
