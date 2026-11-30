"""Calculate descriptive statistics for the selected matrix runs."""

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
