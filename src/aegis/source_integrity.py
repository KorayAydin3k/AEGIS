"""Verify recorded report bytes and current sources separately, without training."""
import hashlib
import json
from pathlib import Path
import re

SBA = "sba-holdout-2022"
RECEIPT = Path("reports/sba-holdout-2022.current-source.json")
HISTORY = Path("reports/sba-holdout-2022.lineage.json")
RECORDER = "benchmarks/record_sba_2022.py"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def check_file(name, expected, kind):
    if digest(name) != expected:
        raise ValueError(f"{kind} mismatch: {name}")


def check_sources(study, sources):
    if not isinstance(sources, dict) or set(sources) != CONTRACT[study]:
        raise ValueError(f"Source inventory mismatch: {study}")
    for name, expected in sources.items():
        check_file(name, expected, f"{study} source")


def current_sba(original, receipt):
    if receipt["historical_manifest_sha256"] != digest(HISTORY):
        raise ValueError("Historical manifest mismatch")
    if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", receipt["replay_checkout_head"]):
        raise ValueError("Invalid replay revision")
    for key in ("research_id", "report_path", "report_sha256", "feature_contract",
                "dataset_sha256_in_generator_order", "target", "training_cutoff", "evaluation_cohort"):
        if original[key] != receipt[key]:
            raise ValueError(f"SBA replay conflict: {key}")
    historical = original["replay_source_sha256"]
    current = receipt["replay_source_sha256"]
    if set(historical) != CONTRACT[SBA] or set(current) != CONTRACT[SBA]:
        raise ValueError("SBA source inventory mismatch")
    if any(current[k] != historical[k] for k in historical if k != RECORDER):
        raise ValueError("SBA generator sources changed")
    if not re.fullmatch("[0-9a-f]{64}", historical[RECORDER]):
        raise ValueError("Invalid historical recorder digest")
    return current


def audit():
    individual = {k: read(f"reports/{k}.lineage.json") for k in INDIVIDUAL}
    auto = read("reports/recorded-auto-replays.json")
    extra = read("reports/supporting-replays.json")["records"]
    if set(auto["records"]) != AUTO or set(extra) != SUPPORT:
        raise ValueError("Research inventory mismatch")
    records = {**individual, **auto["records"], **extra}
    for study, record in records.items():
        path = f"reports/{study}.json"
        if record["report_path"] != path or (study not in AUTO and record["research_id"] != study):
            raise ValueError(f"Report identity mismatch: {study}")
        check_file(path, record["report_sha256"], "Report")
    print(f"Report digests verified: {len(records)}")
    check_sources("auto", auto["source_sha256"])
    for study in AUTO:
        if records[study]["runner"] not in CONTRACT["auto"]:
            raise ValueError(f"Unrecorded auto runner: {study}")
    for study, record in extra.items():
        check_sources(study, record["source_sha256"])
    for study, record in individual.items():
        if study == SBA:
            sources = current_sba(record, read(RECEIPT))
            if sources[RECORDER] != record["replay_source_sha256"][RECORDER]:
                print("SBA 2022 recorder differs from history. Checking the separate replay receipt.")
        elif study == "uci350-holdout":
            sources = {"src/aegis/holdout.py": record["evaluator_sha256"]}
        else:
            sources = record["replay_source_sha256"]
        check_sources(study, sources)
    print(f"Current source files verified: {len(set.union(*CONTRACT.values()))} distinct paths")


INDIVIDUAL = {'sba-calibration-2023',
 'sba-challengers',
 'sba-holdout-2022',
 'sba7a-36m',
 'south-german-credit',
 'uci350-capacity',
 'uci350-catboost-study',
 'uci350-comparison',
 'uci350-forest-study',
 'uci350-holdout',
 'uci350-monitoring'}
AUTO = {'auto-confirmation',
 'auto-exeter',
 'auto-external',
 'auto-frozen',
 'auto-holdout',
 'auto-monotone',
 'auto-recalibration',
 'auto-shift',
 'auto-sponsor',
 'auto-transfer',
 'auto-transport',
 'bridgecrest-2024-1-pilot'}
SUPPORT = {'sba-intervention-2022',
 'uci350-group-ablation',
 'uci350-refit-stability',
 'uci350-subgroup-stability'}
CONTRACT = {'auto': {'benchmarks/auto_confirmation.py',
          'benchmarks/auto_confirmation_plan.json',
          'benchmarks/auto_confirmation_sources.json',
          'benchmarks/auto_exeter.py',
          'benchmarks/auto_exeter_plan.json',
          'benchmarks/auto_exeter_sources.json',
          'benchmarks/auto_external.py',
          'benchmarks/auto_external_sources.json',
          'benchmarks/auto_frozen.py',
          'benchmarks/auto_frozen_plan.json',
          'benchmarks/auto_frozen_sources.json',
          'benchmarks/auto_holdout.py',
          'benchmarks/auto_holdout_plan.json',
          'benchmarks/auto_holdout_sources.json',
          'benchmarks/auto_monotone.py',
          'benchmarks/auto_panel.py',
          'benchmarks/auto_panel_sources.json',
          'benchmarks/auto_recalibration.py',
          'benchmarks/auto_recalibration_sources.json',
          'benchmarks/auto_shift.py',
          'benchmarks/auto_sponsor.py',
          'benchmarks/auto_sponsor_sources.json',
          'benchmarks/auto_transfer.py',
          'benchmarks/auto_transfer_sources.json',
          'benchmarks/auto_transport.py'},
 'sba-calibration-2023': {'benchmarks/aegis_sba_batch.py',
                          'benchmarks/record_sba_2022.py',
                          'benchmarks/record_sba_calibration_2023.py',
                          'benchmarks/sba_calibration_2023.py',
                          'benchmarks/sba_challengers.py',
                          'benchmarks/sba_holdout_2022.py'},
 'sba-challengers': {'benchmarks/sba_challengers.py', 'benchmarks/aegis_sba_batch.py'},
 'sba-holdout-2022': {'benchmarks/aegis_sba_batch.py',
                      'benchmarks/record_sba_2022.py',
                      'benchmarks/sba_challengers.py',
                      'benchmarks/sba_holdout_2022.py'},
 'sba-intervention-2022': {'src/aegis/intervention.py',
                           'src/aegis/review_cost.py',
                           'src/aegis/supporting_evidence.py'},
 'sba7a-36m': {'benchmarks/aegis_sba_batch.py'},
 'south-german-credit': {'benchmarks/south_german.py'},
 'uci350-capacity': {'src/aegis/audit.py',
                     'src/aegis/baseline.py',
                     'src/aegis/calibration.py',
                     'src/aegis/capacity.py',
                     'src/aegis/comparison.py',
                     'src/aegis/holdout.py',
                     'src/aegis/models/selected-xgboost-v1.joblib',
                     'src/aegis/segments.py',
                     'src/aegis/split.py',
                     'src/aegis/xgb_calibration.py'},
 'uci350-catboost-study': {'src/aegis/audit.py',
                           'src/aegis/baseline.py',
                           'src/aegis/calibration.py',
                           'src/aegis/capacity.py',
                           'src/aegis/catboost_study.py',
                           'src/aegis/comparison.py',
                           'src/aegis/holdout.py',
                           'src/aegis/models/selected-xgboost-v1.joblib',
                           'src/aegis/segments.py',
                           'src/aegis/split.py',
                           'src/aegis/xgb_calibration.py'},
 'uci350-comparison': {'src/aegis/audit.py',
                       'src/aegis/baseline.py',
                       'src/aegis/calibration.py',
                       'src/aegis/comparison.py',
                       'src/aegis/split.py'},
 'uci350-forest-study': {'src/aegis/audit.py',
                         'src/aegis/baseline.py',
                         'src/aegis/calibration.py',
                         'src/aegis/capacity.py',
                         'src/aegis/comparison.py',
                         'src/aegis/forest_study.py',
                         'src/aegis/holdout.py',
                         'src/aegis/models/selected-xgboost-v1.joblib',
                         'src/aegis/segments.py',
                         'src/aegis/split.py',
                         'src/aegis/xgb_calibration.py'},
 'uci350-group-ablation': {'src/aegis/audit.py',
                           'src/aegis/baseline.py',
                           'src/aegis/calibration.py',
                           'src/aegis/comparison.py',
                           'src/aegis/group_ablation.py',
                           'src/aegis/segments.py',
                           'src/aegis/split.py',
                           'src/aegis/supporting_evidence.py',
                           'src/aegis/xgb_calibration.py'},
 'uci350-holdout': {'src/aegis/holdout.py'},
 'uci350-monitoring': {'src/aegis/api.py',
                       'src/aegis/audit.py',
                       'src/aegis/baseline.py',
                       'src/aegis/calibration.py',
                       'src/aegis/capacity.py',
                       'src/aegis/comparison.py',
                       'src/aegis/holdout.py',
                       'src/aegis/models/selected-xgboost-v1.joblib',
                       'src/aegis/monitor.py',
                       'src/aegis/release_model.py',
                       'src/aegis/segments.py',
                       'src/aegis/split.py',
                       'src/aegis/xgb_calibration.py'},
 'uci350-refit-stability': {'src/aegis/audit.py',
                            'src/aegis/baseline.py',
                            'src/aegis/calibration.py',
                            'src/aegis/comparison.py',
                            'src/aegis/group_ablation.py',
                            'src/aegis/refit_stability.py',
                            'src/aegis/segments.py',
                            'src/aegis/split.py',
                            'src/aegis/supporting_evidence.py',
                            'src/aegis/xgb_calibration.py'},
 'uci350-subgroup-stability': {'src/aegis/audit.py',
                               'src/aegis/baseline.py',
                               'src/aegis/calibration.py',
                               'src/aegis/comparison.py',
                               'src/aegis/demographics.py',
                               'src/aegis/group_ablation.py',
                               'src/aegis/holdout.py',
                               'src/aegis/operating_point.py',
                               'src/aegis/refit_stability.py',
                               'src/aegis/segments.py',
                               'src/aegis/split.py',
                               'src/aegis/subgroup_stability.py',
                               'src/aegis/supporting_evidence.py',
                               'src/aegis/xgb_calibration.py'}}


if __name__ == "__main__":
    try:
        audit()
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"Source integrity check failed: {error}") from error
