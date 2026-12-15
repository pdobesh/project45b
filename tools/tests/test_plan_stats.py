import io
import json

import plan_stats
from plan_stats import cost_note, count_changes, managed_types, summary


def rc(*actions, type_="aws_ssm_parameter", mode="managed"):
    return {"address": "x", "mode": mode, "type": type_, "change": {"actions": list(actions)}}


def test_counts_like_terraform():
    plan = {"resource_changes": [
        rc("create"), rc("create"), rc("update"), rc("delete"),
        rc("delete", "create"), rc("create", "delete"), rc("no-op"), rc("read"), rc("forget"),
    ]}
    counts = count_changes(plan)
    assert counts == {"add": 4, "change": 1, "destroy": 3, "forget": 1, "resources": 7}
    assert summary(counts) == "4 to add, 1 to change, 3 to destroy, 1 to forget"


def test_empty_plan():
    counts = count_changes({"format_version": "1.2"})
    assert counts["resources"] == 0
    assert summary(counts) == "0 to add, 0 to change, 0 to destroy"


def test_managed_types_count_what_exists_after_apply():
    plan = {"resource_changes": [
        rc("create"), rc("no-op"), rc("delete"), rc("forget"),
        rc("create", type_="aws_cloudwatch_log_group"), rc("read", type_="aws_caller_identity", mode="data"),
    ]}
    assert managed_types(plan) == {"aws_cloudwatch_log_group": 1, "aws_ssm_parameter": 2}


def test_cost_note():
    assert cost_note({"aws_ssm_parameter": 3}).startswith("no charge expected at this size (aws_ssm_parameter x3")
    assert cost_note({"aws_ssm_parameter": 1, "aws_instance": 1}) == "not estimated for aws_instance"
    assert "manages no resources" in cost_note({})


def test_main_prints_counts_and_types_but_no_values(monkeypatch, capsys):
    secret = "value-that-must-not-leave-the-plan"
    plan = {"resource_changes": [
        {**rc("create"), "change": {"actions": ["create"], "after": {"value": secret}}},
    ]}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(plan)))
    assert plan_stats.main([]) == 0
    out = capsys.readouterr().out
    assert secret not in out
    data = json.loads(out)
    assert data["summary"] == "1 to add, 0 to change, 0 to destroy"
    assert data["types"] == {"aws_ssm_parameter": 1}
    assert data["cost"].startswith("no charge expected")
