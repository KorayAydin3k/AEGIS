"""Audit validation subgroups under the original training bootstrap and global queue."""
import hashlib
import json
from pathlib import Path

import numpy as np

from .audit import read_workbook, workbook_rows
from .baseline import development_data, read_partitions
from .comparison import SEED, challenger
from .demographics import audit_groups
from .group_ablation import allocation
from .refit_stability import REFITS, draws, measure
from .xgb_calibration import frozen_parameters, load_selected_raw


def describe(y, weights):
    n, events = len(y), int(y.sum())
    reference, refits = weights[0], weights[1:]
    selected = weights.sum(axis=1)
    caught = weights @ y
    exits = np.maximum(reference - refits, 0).sum(axis=1)
    entries = np.maximum(refits - reference, 0).sum(axis=1)

    def spread(values):
        return np.percentile(values, [5, 50, 95], method="linear").tolist()

    return dict(accounts=n, events=events, original_slots=float(selected[0]),
                original_caught=float(caught[0]), original_capture=float(caught[0] / events) if events else None,
                slots=spread(selected[1:]), caught=spread(caught[1:]),
                capture=spread(caught[1:] / events) if events else None,
                selection=spread(selected[1:] / n), exits=spread(exits), entries=spread(entries),
                exit_share=spread(exits / selected[0]) if selected[0] else None)


def build():
    def raw(name):
        return Path(f"reports/uci350-{name}.json").read_bytes()

    parent = raw("refit-stability")
    prior = json.loads(parent)
    audit = raw("demographics")
    published = json.loads(audit)
    contract = json.loads(raw("split"))
    for record in (prior, published):
        if (record["partition"] != "validation" or record["outcome_month"] != "2005-10"
                or any(record[k] != contract[k] for k in ("manifest_sha256", "source_archive_sha256"))):
            raise ValueError("Incompatible cohort")
    comparison = raw("comparison")
    if (prior["comparison_sha256"] != hashlib.sha256(comparison).hexdigest()
            or prior["seed"] != SEED or prior["refits"] != REFITS):
        raise ValueError("Incompatible training protocol")
    params = frozen_parameters(json.loads(comparison), contract)
    assignments = read_partitions(Path("data/processed/customer-splits.csv").read_bytes(), contract)
    rows = list(workbook_rows(read_workbook(Path("data/raw/uci-350.zip"))))
    data = development_data(rows, assignments)
    train, labels = data["train"]
    valid, y = data["validation"]
    tags = [dict(audit_groups(r), repayment="below_2" if r["PAY_0"] < 2 else "at_least_2")
            for r in rows if assignments[int(r["ID"])] == "validation"]
    model, _ = load_selected_raw(contract)
    slots = prior["slots"]
    scores = model.predict_proba(valid)[:, 1].astype(float)
    base = allocation(scores, slots)
    if (measure(y, scores, base, slots) != prior["reference"]
            or not np.array_equal(base, scores >= published["threshold"])):
        raise ValueError("Original validation queue mismatch")
    queues = [base]
    for idx, expected in zip(draws(labels, REFITS, SEED), prior["runs"], strict=True):
        fit = challenger().set_params(**params).fit(train[idx], labels[idx])
        p = fit.predict_proba(valid)[:, 1].astype(float)
        if measure(y, p, base, slots) != expected:
            raise ValueError("Refit differs from published run")
        queues.append(allocation(p, slots))
    weights = np.stack(queues)
    groups = {}
    for dimension in tags[0]:
        values = np.array([t[dimension] for t in tags])
        groups[dimension] = {}
        for label in sorted(set(values.tolist())):
            mask = values == label
            result = describe(y[mask], weights[:, mask])
            if dimension != "repayment":
                old = published["groups"][dimension][label]
                if (result["accounts"], result["events"], result["original_slots"], result["original_caught"]) != (
                        old["accounts"], old["events"], old["selection"]["count"],
                        old["events"] - old["false_negative"]["count"]):
                    raise ValueError("Demographic baseline mismatch")
            groups[dimension][label] = result
    return dict(research_id="uci350-subgroup-stability", partition="validation", outcome_month="2005-10",
                manifest_sha256=contract["manifest_sha256"], source_archive_sha256=contract["source_archive_sha256"],
                refit_sha256=hashlib.sha256(parent).hexdigest(), demographics_sha256=hashlib.sha256(audit).hexdigest(),
                refits=REFITS, seed=SEED, customers=len(y), events=int(y.sum()), slots=slots,
                percentiles=[5, 50, 95], design="One global rank queue per training refit. Fractional boundary ties.",
                scope="Exploratory within-cohort sensitivity. Percentiles describe refit variation only.",
                groups=groups)


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
