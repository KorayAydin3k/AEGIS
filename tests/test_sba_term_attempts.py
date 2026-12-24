"""Attempt records, retries and the isolation of one comparison from another. Synthetic snapshots only."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "benchmarks"), str(ROOT / "tests")]
import test_sba_term_availability as synthetic  # noqa: E402

attempts, audit, sdc = synthetic.attempts, synthetic.audit, synthetic.sdc
POLICY = synthetic.PLAN["privacy"]["disclosure_control"]["attempts"]


class AttemptCase(synthetic.RunCase):
    COMMIT = "a" * 40

    def setUp(self):
        super().setUp()
        self.records = self.dir / "attempts"
        self.records.mkdir()
        self.plan = self.locked_plan(synthetic.cohort(12)[0])
        self.code = {"commit": self.COMMIT, "modules": {"audit.py": "1" * 64}, "committed": True}
        self.committed = {}

    def commit_records(self):
        self.committed = {path.name: audit.file_digest(path) for path in self.records.iterdir()}

    def execute(self, retry=None, commit_records=True, **code):
        """A run whose records are committed afterwards, as the protocol asks."""
        self.code.update(code)
        with mock.patch.object(attempts, "code_identity", lambda: dict(self.code)), \
                mock.patch.object(attempts, "committed_records", lambda folder: dict(self.committed), create=True):
            try:
                return attempts.execute(self.dir, self.records, self.plan, retry=retry)
            finally:
                if commit_records:
                    self.commit_records()

    def fixed(self, letter):
        """Another commit with other modules."""
        return {"commit": letter * 40, "modules": {"audit.py": letter * 64}}

    def failing(self, error, which="P1"):
        """Something goes wrong while one comparison is analysed."""
        real, marker = audit.analyse, {"P1": "FY2010", "P2": "FY2020"}[which]

        def analyse(paths, *arguments):
            if marker in paths[0].name:
                raise error
            return real(paths, *arguments)

        return mock.patch.object(audit, "analyse", analyse)

    def end(self, name):
        return json.loads((self.records / f"{name}.end.json").read_bytes())

    def by_id(self, report):
        return {comparison["id"]: comparison for comparison in report["comparisons"]}


class IsolationTest(AttemptCase):
    def test_an_unexpected_error_withholds_only_its_own_comparison(self):
        clean = self.by_id(audit.run(self.dir, self.plan))
        for which, other in (("P1", "P2"), ("P2", "P1")):
            for error in (ZeroDivisionError("SECRET 31337"), KeyError("SECRET"), MemoryError(), RecursionError()):
                with self.subTest(which, error=type(error)), self.failing(error, which):
                    found = self.by_id(audit.run(self.dir, self.plan))
                    self.assertEqual(audit.serialize(found[other]), audit.serialize(clean[other]))
                    failed = found[which]
                    self.assertEqual((failed["publication_status"], failed["publication_reason"]),
                                     ("withheld", "internal_error"))
                    self.assertEqual((failed["classification"], failed["reason"], failed["earlier"]["rows"]),
                                     (None, None, None))
                    self.assertNotIn("SECRET", json.dumps(found))

    def test_a_time_limit_withholds_only_its_own_comparison(self):
        clean = self.by_id(audit.run(self.dir, self.plan))
        with self.failing(sdc.TimeLimitReached()):
            found = self.by_id(audit.run(self.dir, self.plan))
        self.assertEqual((found["P1"]["publication_status"], found["P1"]["publication_reason"],
                          found["P1"]["classification"]), ("withheld", "time_limit_reached", None))
        self.assertEqual(audit.serialize(found["P2"]), audit.serialize(clean["P2"]))

    def test_the_limit_covers_reading_the_files_and_the_last_check(self):
        for part in ("check_content", "scan", "check_sources"):
            real, late = getattr(audit, part), []

            def slow(*arguments, real=real, late=late, **keywords):
                if not late:
                    late.append(1)
                    sdc.LIMIT[-1] = 0  # the time ran out while this part was working
                return real(*arguments, **keywords)

            with self.subTest(part), mock.patch.object(audit, part, slow):
                first, second = audit.run(self.dir, self.plan)["comparisons"]
                self.assertEqual((first["publication_reason"], second["publication_status"]),
                                 ("time_limit_reached", "published"))

    def test_an_interruption_by_the_user_is_not_swallowed(self):
        with self.failing(KeyboardInterrupt()), self.assertRaises(KeyboardInterrupt):
            audit.run(self.dir, self.plan)


class RecordTest(AttemptCase):
    def test_every_attempt_has_a_start_and_an_end_record_with_all_fields(self):
        report = self.execute()
        self.assertEqual(sorted(path.name for path in self.records.iterdir()),
                         ["P1-1.end.json", "P1-1.start.json", "P2-1.end.json", "P2-1.start.json"])
        end = self.end("P1-1")
        self.assertEqual((end["attempt"], end["comparison"], end["previous"], end["kind"]), ("P1-1", "P1", None, "first"))
        self.assertEqual((end["code"], end["plan_sha256"]), (self.code, audit.file_digest(self.plan)))
        self.assertEqual(end["sources"], {name: self.digests[name] for name in self.digests if "FY2010" in name})
        self.assertEqual(end["runtime"], attempts.runtime())
        self.assertEqual(end["parameters"], {"seconds": 600, "candidates_per_count": 2000, "first_moves": 6,
                                             "spread_moves": 12, "withheld_below": 10})
        self.assertRegex(end["started"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertLessEqual(end["started"], end["ended"])
        self.assertEqual((end["outcome"], end["publication_status"], end["publication_reason"]),
                         ("finished", "published", None))
        publication = self.by_id(report)["P1"]
        self.assertEqual(end["publication_sha256"], hashlib.sha256(audit.serialize(publication)).hexdigest())
        self.assertEqual(end["publication"], publication)

    def test_the_start_record_exists_before_anything_is_analysed(self):
        seen, real = [], audit.analyse

        def analyse(*arguments):
            seen.append(sorted(path.name for path in self.records.iterdir()))
            return real(*arguments)

        with mock.patch.object(audit, "analyse", analyse):
            self.execute()
        self.assertEqual(seen, [["P1-1.start.json"], ["P1-1.end.json", "P1-1.start.json", "P2-1.start.json"]])

    def test_the_report_names_every_attempt_beside_the_publications(self):
        report = self.execute()
        self.assertEqual([entry["attempt"] for entry in report["attempts"]], ["P1-1", "P2-1"])
        self.assertEqual(report["attempts"][0]["record_sha256"],
                         audit.file_digest(self.records / "P1-1.end.json"))
        self.assertNotIn("publication", report["attempts"][0])

    def test_an_internal_error_is_located_without_its_message(self):
        with self.failing(ZeroDivisionError("SECRET 31337")):
            self.execute()
        end = self.end("P1-1")
        self.assertRegex(end["error"], r"^ZeroDivisionError at \w+\.py:\d+$")
        self.assertIsNone(end["publication_sha256"])
        self.assertIsNone(end["publication"])
        self.assertNotIn("SECRET", (self.records / "P1-1.end.json").read_text())

    def test_no_record_is_ever_replaced(self):
        self.execute()
        before = {path.name: path.read_bytes() for path in self.records.iterdir()}
        with self.assertRaisesRegex(ValueError, "already"):
            self.execute()
        with self.assertRaises(FileExistsError):
            attempts.write_record(self.records / "P1-1.end.json", {"attempt": "P1-1"})
        self.assertEqual({path.name: path.read_bytes() for path in self.records.iterdir()}, before)

    def test_no_borrower_text_reaches_a_record(self):
        self.plan = self.locked_plan([synthetic.loan(n, **synthetic.CANARY) for n in range(1, 13)])
        self.execute()
        for path in self.records.iterdir():
            self.assertNotIn("CANARY", path.read_text())


class RetryTest(AttemptCase):
    def time_out(self):
        with self.failing(sdc.TimeLimitReached()):
            return self.execute()

    def refused(self, pattern, **code):
        before = {path.name: path.read_bytes() for path in self.records.iterdir()}
        with self.assertRaisesRegex(ValueError, pattern):
            self.execute(retry="P1", commit_records=False, **code)
        self.assertEqual({path.name: path.read_bytes() for path in self.records.iterdir()}, before)

    def test_the_limits_are_those_of_the_plan(self):
        self.assertEqual((attempts.FIRST_SECONDS, attempts.TIMEOUT_RETRY_SECONDS, attempts.MAXIMUM),
                         (POLICY["first_seconds"], POLICY["timeout_retry_seconds"], POLICY["maximum"]))
        self.assertEqual((attempts.FIRST_SECONDS, attempts.TIMEOUT_RETRY_SECONDS, attempts.MAXIMUM), (600, 3600, 3))

    def test_a_timeout_retry_changes_the_status_and_not_the_publication(self):
        expected = self.by_id(audit.run(self.dir, self.plan))["P1"]
        first = self.time_out()
        self.assertEqual(self.by_id(first)["P1"]["publication_status"], "withheld")
        original = (self.records / "P1-1.end.json").read_bytes()
        limits, real = [], sdc.time_limit
        with mock.patch.object(sdc, "time_limit", lambda seconds: limits.append(seconds) or real(seconds)):
            report = self.execute(retry="P1")
        self.assertEqual(limits, [3600])  # P2 is not run again
        self.assertEqual(audit.serialize(self.by_id(report)["P1"]), audit.serialize(expected))
        self.assertEqual(audit.serialize(self.by_id(report)["P2"]), audit.serialize(self.by_id(first)["P2"]))
        self.assertEqual((self.records / "P1-1.end.json").read_bytes(), original)
        end = self.end("P1-2")
        self.assertEqual((end["kind"], end["parameters"]["seconds"]), ("timeout_retry", 3600))
        self.assertEqual(end["previous"], {"attempt": "P1-1", "record_sha256": hashlib.sha256(original).hexdigest()})
        self.assertEqual([entry["attempt"] for entry in report["attempts"]], ["P1-1", "P1-2", "P2-1"])

    def test_a_timeout_gets_one_retry_only(self):
        self.time_out()
        with self.failing(sdc.TimeLimitReached()):
            self.execute(retry="P1")
        self.refused("one retry after a time limit")

    def test_a_timeout_retry_needs_the_same_code_and_runtime(self):
        self.time_out()
        self.refused("same commit", commit="b" * 40)
        self.code["commit"] = self.COMMIT
        self.refused("same commit", modules={"audit.py": "2" * 64})
        self.code["modules"] = {"audit.py": "1" * 64}
        with mock.patch.object(attempts, "runtime", lambda: {"python": "9.9.9", "platform": "x"}):
            self.refused("same Python")

    def test_a_software_error_needs_a_new_commit(self):
        with self.failing(ZeroDivisionError()):
            self.execute()
        self.refused("new commit")
        report = self.execute(retry="P1", **self.fixed("b"))
        self.assertEqual(self.by_id(report)["P1"]["publication_status"], "published")
        end = self.end("P1-2")
        self.assertEqual((end["kind"], end["parameters"]["seconds"]), ("software_retry", 600))
        self.assertEqual([entry["code_commit"] for entry in report["attempts"][:2]], ["a" * 40, "b" * 40])

    def test_a_failed_publication_check_counts_as_a_software_error(self):
        with self.failing(sdc.PublicationError("a published breakdown differs from the exact analysis")):
            self.execute()
        self.refused("new commit")
        self.execute(retry="P1", **self.fixed("b"))
        self.assertEqual(self.end("P1-2")["publication_status"], "published")

    def test_there_are_at_most_three_attempts(self):
        for number, commit in enumerate("abc"):
            with self.failing(ZeroDivisionError()):
                self.execute(retry="P1" if number else None, **self.fixed(commit))
        self.refused("three attempts", **self.fixed("d"))

    def test_a_published_comparison_is_never_repeated(self):
        self.execute()
        self.refused("was published", **self.fixed("b"))

    def test_a_retry_needs_an_earlier_attempt(self):
        self.refused("no earlier attempt")

    def test_an_interrupted_attempt_stays_visible_and_is_not_repeated(self):
        with self.failing(KeyboardInterrupt()), self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertEqual(self.end("P1-1")["outcome"], "interrupted")
        self.refused("interrupted")

    def test_other_sources_or_another_plan_are_refused(self):
        self.time_out()
        self.plan = self.locked_plan(synthetic.cohort(13)[0])
        self.refused("same plan and sources")

    def test_a_software_retry_needs_modules_that_no_earlier_attempt_used(self):
        with self.failing(ZeroDivisionError()):
            self.execute()
        self.refused("modules", commit="b" * 40)  # another commit, the same code
        with self.failing(ZeroDivisionError()):
            self.execute(retry="P1", **self.fixed("b"))
        self.refused("modules", commit="c" * 40, modules={"audit.py": "1" * 64})  # back to the first code

    def test_a_timeout_retry_needs_the_same_parameters(self):
        self.time_out()
        with mock.patch.object(sdc, "SEARCH_BUDGET", 5000):
            self.refused("same parameters")

    def test_code_that_is_not_committed_is_refused(self):
        with self.assertRaisesRegex(ValueError, "not committed"):
            self.execute(committed=False)
        self.assertEqual(list(self.records.iterdir()), [])


class TamperTest(AttemptCase):
    """Whoever changes the folder is noticed, as soon as the records were committed once."""

    def setUp(self):
        super().setUp()
        with self.failing(sdc.TimeLimitReached()):
            self.execute()

    def change(self, name, **fields):
        path = self.records / name
        path.write_bytes(audit.serialize({**json.loads(path.read_bytes()), **fields}))

    def stopped(self, pattern, retry="P1"):
        with self.assertRaisesRegex(ValueError, pattern):
            self.execute(retry=retry, commit_records=False)

    def test_deleted_records_do_not_buy_a_new_first_attempt(self):
        for path in self.records.glob("P1-*"):
            path.unlink()
        for retry in (None, "P1"):
            self.stopped("P1-1.* was changed or deleted after it was committed", retry)

    def test_any_committed_record_must_keep_its_bytes(self):
        for name, fields in (("P1-1.end.json", {"publication_reason": "internal_error"}),
                             ("P1-1.start.json", {"kind": "other"}), ("P2-1.end.json", {"ended": "never"})):
            path = self.records / name
            before = path.read_bytes()
            self.change(name, **fields)
            with self.subTest(name):
                self.stopped(f"{name} was changed or deleted")
            path.write_bytes(before)

    def test_a_retry_needs_the_earlier_records_in_a_commit(self):
        self.committed = {}
        self.stopped("commit the records of P1-1")

    def test_records_are_checked_against_each_other_even_before_a_commit(self):
        self.execute(retry="P1")
        cases = {"start and end differ": ("P1-1.start.json", {"kind": "other"}),
                 "an earlier end changed": ("P1-1.end.json", {"ended": "never"}),
                 "the link is cut": ("P1-2.end.json", {"previous": None}),
                 "the publication changed": ("P1-2.end.json", {"publication": {"at_risk": 999}}),
                 "another name inside": ("P1-2.end.json", {"attempt": "P1-7"})}
        for name, (file, fields) in cases.items():
            before = {path.name: path.read_bytes() for path in self.records.iterdir()}
            self.change(file, **fields)
            if "link" in name or "another" in name:
                self.change(file.replace("end", "start"), **fields)
            with self.subTest(name), self.assertRaisesRegex(ValueError, "was changed"):
                attempts.history(self.records, "P1")
            for file, raw in before.items():
                (self.records / file).write_bytes(raw)

    def test_a_gap_in_the_numbers_is_noticed(self):
        self.execute(retry="P1")
        for path in self.records.glob("P1-1.*"):
            path.unlink()
        with self.assertRaisesRegex(ValueError, "was changed"):
            attempts.history(self.records, "P1")

    def test_an_edited_count_is_never_printed(self):
        end = json.loads((self.records / "P2-1.end.json").read_bytes())
        end["publication"]["at_risk"] = 999
        self.change("P2-1.end.json", publication=end["publication"])
        with self.assertRaisesRegex(ValueError, "was changed"):
            attempts.assemble(audit.load_plan(self.plan)[0], "digest", self.records)

    def test_a_record_that_was_cut_off_counts_as_interrupted(self):
        for name in ("P1-1.end.json", "P1-1.start.json"):
            path = self.records / name
            path.write_bytes(path.read_bytes()[:150])
            self.assertEqual(attempts.history(self.records, "P1")[-1]["outcome"], "interrupted")
            self.commit_records()
            self.stopped("interrupted")
        report = attempts.assemble(audit.load_plan(self.plan)[0], "digest", self.records)
        self.assertEqual((report["comparisons"][0]["publication_reason"], report["attempts"][0]["outcome"]),
                         ("interrupted", "interrupted"))

    def test_a_missing_end_record_counts_as_interrupted(self):
        (self.records / "P1-1.end.json").unlink()
        self.assertEqual(attempts.history(self.records, "P1")[-1]["outcome"], "interrupted")


def link(place, target):
    """A symbolic link to a folder, or a junction where Windows does not allow one."""
    try:
        place.symlink_to(target, target_is_directory=True)
    except OSError:
        import _winapi
        _winapi.CreateJunction(str(target), str(place))


class GitCase(AttemptCase):
    """The records in a real repository. Only the identity of the code is made up."""
    MAIN = "trunk"

    def setUp(self):
        super().setUp()
        self.repo = self.dir / "repo"
        self.records = self.repo / POLICY["folder"]
        self.records.mkdir(parents=True)
        place = mock.patch.object(attempts, "FOLDER", self.repo / "benchmarks")
        place.start()
        self.addCleanup(place.stop)
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", f"refs/heads/{self.MAIN}")
        (self.repo / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
        self.commit("start")

    def git(self, *arguments, folder=None):
        done = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               "-c", "commit.gpgsign=false", "-c", "protocol.file.allow=always", *arguments],
                              cwd=folder or self.repo, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    def switch(self, *arguments):
        """Another branch. Git removes a folder it leaves empty, and whoever wants a new attempt puts it back."""
        self.git("checkout", "-q", *arguments)
        self.records.mkdir(parents=True, exist_ok=True)

    def commit(self, message="records"):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def run_here(self, retry=None, folder=None, **code):
        self.code.update(code)
        with mock.patch.object(attempts, "code_identity", lambda: dict(self.code)):
            return attempts.execute(self.dir, folder or self.records, self.plan, retry=retry)

    def time_out(self, retry=None, **code):
        with self.failing(sdc.TimeLimitReached()):
            return self.run_here(retry, **code)

    def break_down(self, retry=None, **code):
        with self.failing(ZeroDivisionError()):
            return self.run_here(retry, **code)

    def refused(self, pattern, retry=None, folder=None, **code):
        """No run, and no file is written anywhere."""
        files = lambda: sorted(str(path) for path in self.dir.rglob("*") if ".git" not in path.parts)
        before = files()
        with mock.patch.object(audit, "analyse", side_effect=AssertionError("something ran")), \
                self.assertRaisesRegex(ValueError, pattern):
            self.run_here(retry, folder, **code)
        self.assertEqual(files(), before)


class FolderTest(GitCase):
    """One folder, whatever is asked for."""

    def test_the_folder_of_the_plan_works_and_is_used_again(self):
        self.assertEqual(attempts.LEDGER, POLICY["folder"])
        self.time_out()
        self.commit()
        self.refused("already has an attempt")
        self.assertEqual(self.by_id(self.run_here("P1"))["P1"]["publication_status"], "published")
        self.commit()
        self.refused("was published", "P1")

    def test_another_or_a_nested_folder_is_refused(self):
        self.run_here()
        self.commit()
        for folder in (self.repo / "elsewhere", self.repo / "benchmarks", self.repo, self.records / "nested",
                       self.dir / "outside"):
            folder.mkdir(exist_ok=True)
            with self.subTest(folder.name):
                self.refused("nowhere else", folder=folder)

    def test_the_same_folder_of_another_repository_is_refused(self):
        other = self.dir / "other"
        self.git("clone", "-q", str(self.repo), str(other))
        (other / POLICY["folder"]).mkdir(parents=True, exist_ok=True)
        self.refused("nowhere else", folder=other / POLICY["folder"])

    def test_a_path_that_climbs_out_is_refused(self):
        (self.repo / "elsewhere").mkdir()
        self.refused("nowhere else", folder=self.records / ".." / ".." / "elsewhere")
        self.refused("nowhere else", folder=self.records / "..")

    def test_a_link_leads_nowhere_new(self):
        outside = self.dir / "outside"
        outside.mkdir()
        link(self.repo / "alias", outside)
        self.refused("nowhere else", folder=self.repo / "alias")
        self.records.rmdir()
        link(self.records, outside)  # the right name, but the files would land elsewhere
        self.refused("nowhere else")

    def test_a_linked_parent_is_refused_too(self):
        moved = self.repo / "moved"
        shutil.move(self.repo / "benchmarks", moved)
        link(self.repo / "benchmarks", moved)
        self.refused("nowhere else")

    def test_a_relative_path_and_an_alias_reach_the_same_records(self):
        link(self.repo / "alias", self.records)
        self.run_here(folder=self.repo / "alias")
        self.assertTrue((self.records / "P1-1.end.json").exists())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)
        self.refused("already has an attempt", folder=Path(POLICY["folder"]))


class HistoryTest(GitCase):
    """Every branch counts, not only the current one."""

    def on_side_branch(self, run, *arguments, **keywords):
        """An attempt whose records are is committed on another branch only."""
        self.switch("-b", "side")
        run(*arguments, **keywords)
        self.commit()
        self.switch(self.MAIN)

    def test_a_published_comparison_on_another_branch_is_not_run_again(self):
        self.on_side_branch(self.run_here)
        self.assertFalse(list(self.records.glob("*")))
        self.refused("P1-1.* is committed on another branch")
        self.git("checkout", "side", "--", POLICY["folder"])
        self.refused("already has an attempt")
        self.refused("P1-1 was published", "P1")

    def test_a_remote_tracking_ref_counts(self):
        self.on_side_branch(self.run_here)
        clone = self.dir / "clone"
        self.git("clone", "-q", str(self.repo), str(clone))
        self.assertEqual(self.git("branch", "--format=%(refname:short)", folder=clone), self.MAIN)
        (clone / POLICY["folder"]).mkdir(parents=True)
        with mock.patch.object(attempts, "FOLDER", clone / "benchmarks"):
            self.refused("is committed on another branch", folder=clone / POLICY["folder"])

    def test_an_environment_that_names_another_repository_changes_nothing(self):
        self.on_side_branch(self.run_here)
        other = self.dir / "other"
        other.mkdir()
        self.git("init", "-q", folder=other)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(self.repo)}):
            self.refused("is committed on another branch")

    def test_a_replacement_object_does_not_hide_records(self):
        self.on_side_branch(self.run_here)
        self.git("replace", "side", self.MAIN)
        self.refused("is committed on another branch")

    def test_a_tag_and_a_detached_head_count(self):
        self.on_side_branch(self.run_here)
        self.git("tag", "kept", "side")
        self.git("branch", "-qD", "side")
        self.refused("is committed on another branch")
        self.switch("kept")
        self.git("tag", "-d", "kept")
        self.refused("already has an attempt")

    def test_the_limit_of_three_counts_all_branches(self):
        self.break_down()
        self.commit()
        for letter in "bc":  # each attempt is committed on a branch of its own
            self.switch("-b", f"branch-{letter}")
            self.break_down("P1", **self.fixed(letter))
            self.commit()
        self.switch(self.MAIN)
        self.assertEqual(len(list(self.records.glob("P1-*"))), 2)
        self.refused("P1-2.* is committed on another branch", "P1", **self.fixed("d"))
        self.git("checkout", "branch-c", "--", POLICY["folder"])
        self.refused("three attempts", "P1", **self.fixed("d"))

    def test_equal_copies_on_several_branches_count_once(self):
        self.time_out()
        self.commit()
        self.git("branch", "copy")
        self.switch("--orphan", "unrelated")
        self.commit("the same records without a common commit")
        report = self.run_here("P1")
        self.assertEqual([entry["attempt"] for entry in report["attempts"]], ["P1-1", "P1-2", "P2-1"])

    def test_two_clones_that_ran_the_same_attempt_contradict_each_other(self):
        self.break_down()
        self.commit()
        clone = self.dir / "clone"
        self.git("clone", "-q", str(self.repo), str(clone))
        here, there = (self.repo, self.records), (clone, clone / POLICY["folder"])
        for (self.repo, self.records), letter in ((here, "b"), (there, "c")):  # neither can know of the other
            with mock.patch.object(attempts, "FOLDER", self.repo / "benchmarks"):
                self.break_down("P1", **self.fixed(letter))
                self.commit()
        self.git("fetch", "-q", "origin", folder=clone)
        self.git("remote", "add", "clone", str(clone), folder=here[0])
        self.git("fetch", "-q", "clone", folder=here[0])
        for self.repo, self.records in (here, there):
            with self.subTest(self.repo.name), mock.patch.object(attempts, "FOLDER", self.repo / "benchmarks"):
                self.refused("P1-2.*json has two versions", "P1", **self.fixed("d"))

    def test_a_note_beside_the_records_is_allowed_and_a_link_is_not(self):
        (self.records / "README.md").write_bytes(b"note\n")
        self.commit("note")
        self.run_here()
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.repo, input=b"elsewhere",
                              check=True, capture_output=True).stdout.decode().strip()
        self.commit()
        for place in (f"{POLICY['folder']}/P1-2.start.json", POLICY["folder"]):
            self.git("checkout", "-qb", "linked")
            self.git("rm", "-rq", "--cached", POLICY["folder"])
            self.git("update-index", "--add", "--cacheinfo", f"120000,{blob},{place}")
            self.git("commit", "-qm", "a link in place of records")
            self.git("symbolic-ref", "HEAD", f"refs/heads/{self.MAIN}")
            self.git("reset", "-q")
            with self.subTest(place):
                self.refused("is no attempt record")
            self.git("branch", "-qD", "linked")

    def test_a_record_changed_in_a_later_commit_is_refused(self):
        self.time_out()
        self.commit()
        record = self.records / "P1-1.end.json"
        before = record.read_bytes()
        record.write_bytes(before.replace(b"time_limit_reached", b"internal_error"))
        self.commit("rewrite")
        self.refused("P1-1.end.json has two versions", "P1")
        record.write_bytes(before)
        self.commit("undo")
        self.refused("P1-1.end.json has two versions", "P1")

    def test_a_deletion_in_a_later_commit_is_noticed(self):
        self.time_out()
        self.commit()
        for path in self.records.glob("P1-*"):
            path.unlink()
        self.commit("hide")
        self.refused("P1-1.* was changed or deleted")

    def test_a_merge_that_drops_the_records_does_not_hide_them(self):
        self.on_side_branch(self.run_here)
        (self.repo / "note.txt").write_bytes(b"note\n")
        self.commit("note")
        self.git("merge", "-q", "-s", "ours", "-m", "drop", "side")
        self.git("branch", "-qD", "side")
        self.refused("was changed or deleted")

    def test_a_record_that_only_a_merge_commit_holds_is_seen(self):
        self.switch("-b", "side")
        (self.repo / "note.txt").write_bytes(b"note\n")
        self.commit("note")
        self.switch(self.MAIN)
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.run_here()
        self.commit("merge with records")
        self.switch("side")
        self.refused("is committed on another branch")

    def test_committed_records_that_contradict_each_other_are_refused(self):
        self.time_out()
        end = self.records / "P2-1.end.json"
        record = json.loads(end.read_bytes())
        record["publication"]["at_risk"] = 999
        end.write_bytes(audit.serialize(record))
        self.commit("edited before the first commit")
        self.refused("P2-1 was changed", "P1")  # also when the other comparison is asked for

    def test_a_committed_gap_is_refused(self):
        self.break_down()
        self.commit()
        self.break_down("P1", **self.fixed("b"))
        self.switch("--orphan", "gap")
        self.git("branch", "-qD", self.MAIN)
        for path in self.records.glob("P1-1.*"):
            path.unlink()
        self.commit("only the second attempt")
        self.refused("gap", "P1", **self.fixed("c"))

    def test_a_committed_record_that_was_cut_off_is_no_free_attempt(self):
        self.time_out()
        end = self.records / "P1-1.end.json"
        end.write_bytes(end.read_bytes()[:150])
        self.commit()
        self.refused("P1-1 was interrupted", "P1")
        self.refused("already has an attempt")

    def test_a_json_file_that_is_no_record_is_refused(self):
        for name in ("P1-4.start.json", "P1-0.end.json", "P3-1.start.json", "p1-1.start.json", "nested/P1-1.end.json"):
            path = self.records / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"{}\n")
            self.switch("-b", "stray")
            self.commit("stray")
            with self.subTest(name):
                self.refused("is no attempt record")
            self.switch(self.MAIN)
            self.git("branch", "-qD", "stray")

    def test_the_names_of_records_are_those_of_the_plan(self):
        for comparison in synthetic.PLAN["comparisons"]:
            for number in range(1, POLICY["maximum"] + 1):
                self.assertTrue(attempts.RECORD.fullmatch(f"{comparison['id']}-{number}.start.json"))


class IncompleteHistoryTest(GitCase):
    """What git cannot show stops the run."""

    def test_a_shallow_repository_is_refused_until_it_is_complete(self):
        self.run_here()
        self.commit()
        self.git("rm", "-qr", POLICY["folder"])
        self.commit("the newest commit no longer holds them")
        clone = self.dir / "clone"
        self.git("clone", "-q", "--depth", "1", self.repo.as_uri(), str(clone))
        folder = clone / POLICY["folder"]
        folder.mkdir(parents=True)
        with mock.patch.object(attempts, "FOLDER", clone / "benchmarks"):
            self.refused("shallow", folder=folder)
            self.git("fetch", "-q", "--unshallow", folder=clone)
            self.refused("was changed or deleted", folder=folder)

    def test_a_remote_that_was_never_fetched_is_refused(self):
        origin = self.dir / "origin.git"
        self.git("clone", "-q", "--bare", str(self.repo), str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.refused("origin was never fetched")
        self.git("fetch", "-q", "origin")
        self.run_here()

    def test_a_folder_outside_a_repository_is_refused(self):
        plain = self.dir / "plain"
        (plain / POLICY["folder"]).mkdir(parents=True)
        with mock.patch.object(attempts, "FOLDER", plain / "benchmarks"):
            self.refused("git repository", folder=plain / POLICY["folder"])

    def test_a_damaged_repository_is_refused(self):
        (self.repo / ".git/refs/heads/damaged").write_text("1" * 40 + "\n")
        self.refused("history .* cannot be read")

    def test_a_missing_object_is_refused(self):
        self.time_out()
        self.commit()
        blob = self.git("rev-parse", f"HEAD:{POLICY['folder']}/P1-1.end.json")
        path = self.repo / ".git/objects" / blob[:2] / blob[2:]
        path.chmod(0o600)
        path.unlink()
        self.refused("cannot be read", "P1")

    def test_a_machine_without_git_is_refused(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.dir)}):
            self.refused("git repository")

    def test_what_stays_unseen_is_what_the_plan_says(self):
        """The boundary: a deleted branch and another clone leave nothing to find here."""
        clone = self.dir / "clone"
        self.git("clone", "-q", str(self.repo), str(clone))
        self.git("checkout", "-qb", "side")
        self.run_here()
        self.commit()
        self.git("checkout", "-q", self.MAIN)
        self.git("branch", "-qD", "side")
        self.records.mkdir(parents=True, exist_ok=True)
        (clone / POLICY["folder"]).mkdir(parents=True)
        self.assertEqual(attempts.committed_records(self.records), {})
        with mock.patch.object(attempts, "FOLDER", clone / "benchmarks"):
            self.assertEqual(attempts.committed_records(clone / POLICY["folder"]), {})
        for words in ("another clone", "not fetched", "deleted here", "external register"):
            self.assertIn(words, POLICY["boundary"])


class CommandLineTest(GitCase):
    """The program itself with its real modules, its real code identity and a real repository."""

    def test_no_way_around_the_folder_or_the_branch(self):
        code = self.repo / "benchmarks"
        self.records.rmdir()
        for name in attempts.MODULES:
            text = (ROOT / "benchmarks" / name).read_bytes().decode()
            (code / name).write_bytes(text.replace(synthetic.APPROVED, audit.file_digest(self.plan)).encode())
        for suffix in (".json", ".sha256"):
            shutil.copy(self.plan.with_suffix(suffix), code / f"sba_term_availability_plan{suffix}")
        self.commit("code")

        def command(folder, *arguments):
            done = subprocess.run([sys.executable, "-B", str(code / "sba_term_availability.py"),
                                   "--data-dir", str(self.dir), "--attempts", str(folder), *arguments],
                                  capture_output=True, text=True)
            return done.returncode, done.stderr.strip()

        elsewhere = self.repo / "elsewhere"
        elsewhere.mkdir()
        self.assertIn("nowhere else", command(elsewhere)[1])
        self.git("checkout", "-qb", "side")
        self.assertEqual(command(self.records), (0, ""))  # the first run creates the folder
        self.commit()
        self.git("checkout", "-q", self.MAIN)
        self.assertFalse(self.records.exists())
        returned, message = command(self.records)
        self.assertEqual(returned, 1)
        self.assertRegex(message, "^Audit stopped: P1-1.* is committed on another branch")
        self.assertFalse(self.records.exists() or list(elsewhere.iterdir()))


class CodeIdentityTest(unittest.TestCase):
    def test_it_names_the_commit_and_whether_it_holds_these_bytes(self):
        found = attempts.code_identity()
        if found["committed"]:
            self.assertRegex(found["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(sorted(found["modules"]), ["sba_term_attempts.py", "sba_term_availability.py",
                                                    "sba_term_disclosure.py"])
        self.assertEqual(found["modules"]["sba_term_disclosure.py"],
                         audit.file_digest(ROOT / "benchmarks/sba_term_disclosure.py"))
        with mock.patch.object(attempts, "committed_bytes", lambda name: (ROOT / "benchmarks" / name).read_bytes()):
            self.assertTrue(attempts.code_identity()["committed"])
        with mock.patch.object(attempts, "committed_bytes", lambda name: b"other"):
            self.assertFalse(attempts.code_identity()["committed"])


if __name__ == "__main__":
    unittest.main()
