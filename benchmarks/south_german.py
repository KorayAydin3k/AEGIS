"""Reproduce the South German Credit pilot from the AEGIS repository root."""
import platform
import subprocess
from importlib.metadata import version
from tempfile import NamedTemporaryFile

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
    parser.add_argument("--verify-replay", action="store_true",
                        help="Compare with the published JSON and write a replay manifest on equality")
    args = parser.parse_args()
    generator = Path(__file__).resolve()
    repo = generator.parents[1]
    source_hash = hashlib.sha256(generator.read_bytes()).hexdigest()
    if args.archive:
        raw = args.archive.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            raw = response.read()
    report = json.dumps(evaluate(raw), indent=2, allow_nan=False) + "\n"
    path = Path("reports/south-german-credit.json")
    if args.verify_replay:
        published = (repo / path).read_bytes()
        result = json.loads(report)
        if result != json.loads(published):
            raise SystemExit("Replay differs from the published report.")
        if hashlib.sha256(generator.read_bytes()).hexdigest() != source_hash:
            raise SystemExit("Generator changed during replay.")
        manifest = {
            "schema_version": 1, "research_id": "south-german-credit",
            "evidence_type": "verified replay of published JSON",
            "report_path": path.as_posix(), "report_sha256": hashlib.sha256(published).hexdigest(),
            "replay_checkout_head": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip(),
            "replay_source_sha256": {generator.relative_to(repo).as_posix(): source_hash},
            "runtime": {"python": platform.python_version(),
                        **{p: version(p) for p in ("numpy", "scikit-learn", "scipy")}},
            "dataset_source": URL, "dataset_sha256": result["sha256"],
            "target": result["target"], "feature_contract": result["inputs"],
            "validation": result["validation"], "training_cutoff": None,
            "prediction_horizon": None,
            "limitation": "Oversampled bad credits. Evaluation is within this historical sample.",
            "reproduction_command": "python benchmarks/south_german.py --verify-replay",
        }
        dest = (repo / path).with_suffix(".lineage.json")
        with NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            temp = Path(f.name)
        try:
            temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)
        print(f"Verified {path} and wrote {dest.name}")
        return
    path.parent.mkdir(exist_ok=True)
    path.write_text(report, encoding="utf-8", newline="\n")
    print(report, end="")


if __name__ == "__main__":
    main()
