"""Load the complete fitted pipeline published for the research API."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import joblib
from sklearn.pipeline import Pipeline


MODEL_FILE = Path(__file__).with_name("models") / "selected-xgboost-v1.joblib"
MODEL_SHA256 = "6c1aa131421159b3a24187841ce6af5342313a64337ea8a65e2876092bc3eb01"


def load_release_pipeline() -> Pipeline:
    content = MODEL_FILE.read_bytes()
    if sha256(content).hexdigest() != MODEL_SHA256:
        raise ValueError("Published pipeline file failed SHA-256 verification")
    return joblib.load(BytesIO(content))["pipeline"]
