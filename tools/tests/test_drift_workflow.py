"""Regression tests of .github/workflows/drift.yml (PLAN.md, Phase 8; decision O2).

tools/check_workflows.py checks the general rules. These tests pin what is specific to this file: it
runs only on `main` with the plan role, the issue step gets the token and reports even a failed check,
and the plan is never applied or uploaded.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "drift.yml"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def job(workflow):
    assert list(workflow["jobs"]) == ["drift"]
    return workflow["jobs"]["drift"]


def steps_by_name(job):
    return {s.get("name", s.get("uses", "")): (i, s) for i, s in enumerate(job["steps"])}


def test_triggers_permissions_and_concurrency(workflow):
    # YAML 1.1 reads `on` as True. The trust pins job_workflow_ref to this file, so no workflow_call.
    assert workflow["name"] == "drift"
    assert set(workflow[True]) == {"schedule", "workflow_dispatch"}
    assert workflow[True]["schedule"] == [{"cron": "23 5 * * 1"}]
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {"group": "drift", "cancel-in-progress": False}


def test_job_runs_on_main_with_the_plan_role_only(job):
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["permissions"] == {"contents": "read", "id-token": "write", "issues": "write"}
    assert "environment" not in job
    text = yaml.safe_dump(job)
    assert "oidc_env.sh rl-ci-plan" in text and "rl-ci-apply" not in text


def test_plan_is_a_normal_detailed_plan_and_is_never_applied_or_uploaded(job):
    steps = steps_by_name(job)
    plan = steps["terraform plan (drift)"][1]
    assert plan["if"] == "steps.init.outputs.code == '0'"
    assert "-detailed-exitcode -out=tfplan" in plan["run"]
    assert "-refresh-only" not in plan["run"]
    text = yaml.safe_dump(job)
    assert not re.search(r"\bterraform\b[^\n]*\bapply\b", text)
    assert "aws s3" not in text and "upload-artifact" not in text


def test_issue_step_gets_the_token_and_reports_every_outcome(job):
    steps = steps_by_name(job)
    index, issue = steps["Drift issue (masked)"]
    assert issue["if"] == "${{ !cancelled() }}"
    assert issue["env"]["GITHUB_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"
    assert issue["run"].startswith("python tools/drift_issue.py ")
    assert index > steps["Plan summary (counts and addresses)"][0]
    holders = [s.get("name") for s in job["steps"] if "GITHUB_TOKEN" in yaml.safe_dump(s)]
    assert holders == ["Drift issue (masked)"]


def test_result_fails_only_on_a_broken_check(job):
    result = steps_by_name(job)["Result"][1]["run"]
    assert '[ "$PLAN_CODE" = 2 ]' in result and "::warning::Drift" in result
    assert '[ "$PLAN_CODE" != 0 ]' in result and "exit 1" in result
