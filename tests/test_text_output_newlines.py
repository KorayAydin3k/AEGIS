"""Generated reports and replay manifests use UTF-8, LF and forward-slash paths on every platform."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
REPORT = Path("reports/south-german-credit.json")
NATIVE_WRITE_TEXT = Path.write_text
# Only evaluate() needs the scientific stack, and these tests replace it.
SCIENTIFIC = ("numpy", "sklearn", "sklearn.compose", "sklearn.linear_model", "sklearn.metrics",
              "sklearn.model_selection", "sklearn.pipeline", "sklearn.preprocessing")


def windows_newlines():
    """Apply the Windows newline default elsewhere, so that Linux CI can catch a regression."""
    if os.linesep == "\r\n":
        return contextlib.nullcontext()

    def write_text(path, data, encoding=None, errors=None, newline=None):
        return NATIVE_WRITE_TEXT(path, data, encoding, errors, "\r\n" if newline is None else newline)

    return mock.patch.object(Path, "write_text", write_text)


def utf16_locale():
    """Make the platform encoding visibly differ from UTF-8, even for ASCII text."""
    def write_text(path, data, encoding=None, errors=None, newline=None):
        return NATIVE_WRITE_TEXT(path, data, encoding or "utf-16", errors, newline)

    return mock.patch.object(Path, "write_text", write_text)


def windows_report_path(module):
    """Make the recorder's relative report path a Windows path, so that Linux CI sees backslashes."""
    def path(*parts):
        return PureWindowsPath(*parts) if parts == (REPORT.as_posix(),) else Path(*parts)

    return mock.patch.object(module, "Path", path)


def load_copy(root, relative):
    """Load a script from a throwaway checkout, so its repository paths resolve inside it."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / relative, target)
    spec = importlib.util.spec_from_file_location(target.stem + "_under_test", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TextOutputTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "reports").mkdir()

    def assert_lf_json(self, path):
        data = path.read_bytes()
        self.assertEqual(data.count(b"\r"), 0, f"carriage returns in {path.name}")
        parsed = json.loads(data)
        self.assertEqual(data, (json.dumps(parsed, indent=2) + "\n").encode("utf-8"))
        return parsed

    def assert_matches_record(self, study, manifest):
        """Apart from the replay's own identity, a manifest must equal the committed record."""
        self.assertEqual(manifest["report_path"], f"reports/{study}.json")
        record = json.loads((ROOT / f"reports/{study}.lineage.json").read_bytes())
        identity = {"replay_checkout_head", "replay_source_sha256", "runtime"}
        self.assertEqual({key: value for key, value in manifest.items() if key not in identity},
                         {key: value for key, value in record.items() if key not in identity})

    def run_south_german(self, result, *arguments, windows_paths=False):
        with mock.patch.dict(sys.modules, {name: mock.MagicMock() for name in SCIENTIFIC}):
            module = load_copy(self.root, "benchmarks/south_german.py")
        archive = self.root / "archive.zip"
        archive.write_bytes(b"not read, because evaluate() is replaced")
        with mock.patch.object(module, "evaluate", return_value=result), \
                mock.patch.object(module, "version", return_value="0"), \
                mock.patch.object(module.subprocess, "check_output", return_value="0" * 40 + "\n"), \
                mock.patch.object(sys, "argv", ["south_german.py", "--archive", str(archive), *arguments]), \
                (windows_report_path(module) if windows_paths else contextlib.nullcontext()), \
                contextlib.chdir(self.root), contextlib.redirect_stdout(io.StringIO()):
            module.main()

    def run_sba_recorder(self, report, published, cohort="cohort", command="command"):
        module = load_copy(self.root, "benchmarks/record_sba_2022.py")
        (self.root / report).write_bytes(published)
        (self.root / "source.py").write_bytes(b"pass\n")

        def check_output(arguments, **kwargs):
            return "0" * 40 + "\n" if arguments[0] == "git" else published

        with mock.patch.object(module, "version", return_value="0"), \
                mock.patch.object(module.subprocess, "check_output", check_output), \
                contextlib.redirect_stdout(io.StringIO()):
            module.record_replay(report.stem, report, "generator.py", ("source.py",), cohort, command)

    def test_south_german_report_reproduces_the_published_bytes(self):
        published = (ROOT / REPORT).read_bytes()
        with windows_newlines():
            self.run_south_german(json.loads(published))
        written = (self.root / REPORT).read_bytes()
        self.assertEqual(written.count(b"\r"), 0, "carriage returns in the report")
        self.assertEqual(written, published)

    def test_south_german_report_ignores_the_locale_encoding(self):
        with utf16_locale():
            self.run_south_german(json.loads((ROOT / REPORT).read_bytes()))
        self.assertEqual((self.root / REPORT).read_bytes()[:1], b"{")

    def test_south_german_replay_manifest_uses_lf(self):
        published = (ROOT / REPORT).read_bytes()
        (self.root / REPORT).write_bytes(published)
        with windows_newlines():
            self.run_south_german(json.loads(published), "--verify-replay")
        manifest = self.assert_lf_json((self.root / REPORT).with_suffix(".lineage.json"))
        self.assertEqual(manifest["report_sha256"], hashlib.sha256(published).hexdigest())

    def test_sba_replay_manifest_uses_lf(self):
        published = json.dumps({"source_hashes": ["a" * 64]}).encode("utf-8")
        with windows_newlines():
            self.run_sba_recorder(Path("reports/sample.json"), published)
        manifest = self.assert_lf_json(self.root / "reports/sample.lineage.json")
        self.assertEqual(manifest["report_sha256"], hashlib.sha256(published).hexdigest())

    def test_south_german_replay_manifest_keeps_the_recorded_report_path(self):
        published = (ROOT / REPORT).read_bytes()
        (self.root / REPORT).write_bytes(published)
        self.run_south_german(json.loads(published), "--verify-replay", windows_paths=True)
        manifest = json.loads((self.root / REPORT).with_suffix(".lineage.json").read_bytes())
        self.assert_matches_record("south-german-credit", manifest)

    def test_sba_replay_manifest_keeps_the_recorded_report_path(self):
        study = "sba-holdout-2022"
        self.run_sba_recorder(PureWindowsPath(f"reports/{study}.json"),
                              (ROOT / f"reports/{study}.json").read_bytes(),
                              "First disbursement in calendar year 2022",
                              "python benchmarks/record_sba_2022.py")
        manifest = json.loads((self.root / f"reports/{study}.lineage.json").read_bytes())
        self.assert_matches_record(study, manifest)


if __name__ == "__main__":
    unittest.main()
