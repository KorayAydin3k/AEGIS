import pytest

from aegis import release_model


def test_reject_changed_bytes_before_loading(tmp_path, monkeypatch):
    path = tmp_path / "modified.joblib"
    path.write_bytes(b"changed")
    monkeypatch.setattr(release_model, "MODEL_FILE", path)
    monkeypatch.setattr(release_model.joblib, "load", lambda _: pytest.fail("Unverified file reached loader"))
    with pytest.raises(ValueError, match="SHA-256"):
        release_model.load_release_pipeline()
