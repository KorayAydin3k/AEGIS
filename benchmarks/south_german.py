"""Reproduce the South German Credit pilot from the AEGIS repository root."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

URL = "https://archive.ics.uci.edu/static/public/522/south+german+credit.zip"
SHA = "0b40d40eb7321693d559e247a556f88a6cc8df8489c3cb2ae084db7592584551"
CAT = "laufkont moral verw sparkont beszeit buerge verm weitkred wohn beruf telef".split()
NUM = "laufzeit hoehe rate wohnzeit bishkred pers".split()


def evaluate(raw):
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("UCI archive checksum differs from the reference snapshot")
    with ZipFile(io.BytesIO(raw)) as archive:
        with archive.open("SouthGermanCredit.asc") as stream:
            names = stream.readline().decode("ascii").split()
            rows = np.loadtxt(stream)
    target = (rows[:, names.index("kredit")] == 0).astype(int)
    cat = [names.index(name) for name in CAT]
    num = [names.index(name) for name in NUM]
    prep = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), cat),
                              ("num", StandardScaler(), num)])
    cv = StratifiedKFold(5, shuffle=True, random_state=42)
    model = make_pipeline(prep, LogisticRegression(max_iter=1000))
    x = rows[:, :-1]
    prob = cross_val_predict(model, x, target, cv=cv, method="predict_proba")[:, 1]
    baseline = np.empty(len(target))
    for train, test in cv.split(x, target):
        baseline[test] = target[train].mean()
    slots = len(target) // 10
    top = np.argsort(-prob, kind="stable")[:slots]
    return dict(source=URL, sha256=SHA, target="kredit == 0", inputs=CAT + NUM,
                validation="Five stratified folds, shuffled with seed 42. Pooled out-of-fold rankings; ties follow file order.",
                loans=len(target), bad=int(target.sum()), reviewed=slots,
                bad_in_review=int(target[top].sum()), random_expected=slots * float(target.mean()),
                roc_auc=float(roc_auc_score(target, prob)), log_loss=float(log_loss(target, prob)),
                prior_log_loss=float(log_loss(target, baseline)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use a local copy of the original UCI ZIP")
    args = parser.parse_args()
    if args.archive:
        raw = args.archive.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            raw = response.read()
    report = json.dumps(evaluate(raw), indent=2, allow_nan=False) + "\n"
    path = Path("reports/south-german-credit.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(report)
    print(report, end="")


if __name__ == "__main__":
    main()
