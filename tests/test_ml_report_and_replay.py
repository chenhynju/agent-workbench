import pytest
from pydantic import ValidationError

from app.workbench.ml.agents import Report, Review
from app.workbench.ml.replay import equivalent


def test_unlabeled_replay_rejects_changed_rows_labels_and_missing_outputs():
    result = {"labels": [0, 1, 1], "inertia": 2.0, "silhouette": None}
    assert equivalent({**result, "inertia": 2.0 + 1e-10}, result)
    assert not equivalent({**result, "labels": [1, 0, 1]}, result)
    assert not equivalent({**result, "labels": [0, 1]}, result)
    assert not equivalent({"labels": [0, 1, 1], "inertia": 2.0}, result)
    assert not equivalent({**result, "inertia": float('nan')}, result)


def test_report_model_cannot_supply_authoritative_provenance():
    Report(summary="实际指标解释", limitations=["合成数据"])
    with pytest.raises(ValidationError):
        Report(summary="实际指标解释", limitations=["合成数据"], evidence=["invented-job"])


def test_reviewer_cannot_approve_unresolved_issues():
    with pytest.raises(ValidationError):
        Review(accepted=True, issues=["指标尚未核对"])
    assert not Review(accepted=False, issues=["指标尚未核对"]).accepted
