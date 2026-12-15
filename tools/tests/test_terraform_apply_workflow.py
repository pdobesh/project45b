"""Regression tests of .github/workflows/terraform-apply.yml (PLAN.md decisions S3, C1, C2, O2).

tools/check_workflows.py checks the general rules of every workflow. What it cannot check is the
order inside this one file: the apply job applies only the downloaded plan file whose SHA-256 the
plan job published. These tests pin that order, so a later edit cannot drop the check unnoticed.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "terraform-apply.yml"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def steps_by_id(job):
    return {s["id"]: (i, s) for i, s in enumerate(job["steps"]) if "id" in s}


def test_triggers_and_concurrency(workflow):
    # YAML 1.1 reads `on` as True. The trust pins job_workflow_ref, so no workflow_call.
    assert workflow[True] == {"push": {"branches": ["main"]}, "workflow_dispatch": None}
    assert workflow["concurrency"] == {"group": "terraform-apply", "cancel-in-progress": False}
    assert workflow["permissions"] == {"contents": "read"}


def test_plan_job_uses_the_plan_role_and_publishes_key_and_hash(workflow):
    plan = workflow["jobs"]["plan"]
    assert "environment" not in plan
    assert plan["if"] == "github.ref == 'refs/heads/main'"
    assert plan["outputs"] == {
        "changes": "${{ steps.upload.outputs.changes }}",
        "plan_key": "${{ steps.upload.outputs.key }}",
        "plan_sha256": "${{ steps.upload.outputs.sha256 }}",
    }
    text = yaml.safe_dump(plan)
    assert "oidc_env.sh rl-ci-plan" in text and "rl-ci-apply" not in text
    ids = steps_by_id(plan)
    upload = ids["upload"][1]
    assert upload["if"] == "steps.plan.outputs.code == '2'"
    run = upload["run"]
    assert 'key="project45b/plans/${GITHUB_SHA}-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.tfplan"' in run
    assert "sha256sum infra/lab/tfplan" in run
    assert "echo \"changes=true\"" in run
    assert ids["plan"][0] < ids["upload"][0]
    assert "-detailed-exitcode -out=tfplan" in ids["plan"][1]["run"]


def test_apply_job_runs_only_with_changes_in_lab_with_the_apply_role(workflow):
    apply = workflow["jobs"]["apply"]
    assert apply["needs"] == "plan"
    assert apply["if"] == "needs.plan.outputs.changes == 'true'"
    assert apply["environment"] == "lab"
    text = yaml.safe_dump(apply)
    assert "oidc_env.sh rl-ci-apply" in text and "rl-ci-plan" not in text


def test_apply_job_applies_only_the_checked_plan_file(workflow):
    apply = workflow["jobs"]["apply"]
    ids = steps_by_id(apply)
    order = [ids[name][0] for name in ("init", "download", "hash", "apply", "delete")]
    assert order == sorted(order)

    download = ids["download"][1]
    assert download["if"] == "steps.init.outputs.code == '0'"
    assert download["env"]["PLAN_KEY"] == "${{ needs.plan.outputs.plan_key }}"
    assert "^project45b/plans/${GITHUB_SHA}-${GITHUB_RUN_ID}-[0-9]+\\.tfplan$" in download["run"]
    assert "infra/lab/tfplan" in download["run"]

    check = ids["hash"][1]
    assert check["if"] == "steps.download.outputs.code == '0'"
    assert check["env"]["PLAN_SHA256"] == "${{ needs.plan.outputs.plan_sha256 }}"
    assert 'echo "${PLAN_SHA256}  infra/lab/tfplan" | sha256sum --check --strict -' in check["run"]
    assert "set -euo pipefail" in check["run"]

    step = ids["apply"][1]
    assert step["if"] == "steps.hash.outcome == 'success'"
    command = re.sub(r"\\\n\s*", " ", step["run"])
    assert re.search(r"terraform -chdir=infra/lab apply -input=false .* tfplan >> ", command)
    assert "-auto-approve" not in command and " plan " not in command

    delete = ids["delete"][1]
    assert delete["if"] == "steps.apply.outputs.code == '0'"
    assert 'aws s3 rm "s3://tfstate-${ACCOUNT_ID}-eu-north-1/${PLAN_KEY}"' in delete["run"]


def test_every_terraform_apply_in_the_workflow_is_the_checked_one(workflow):
    runs = [s.get("run", "") for job in workflow["jobs"].values() for s in job["steps"]]
    applying = [r for r in runs if re.search(r"\bterraform\b[^\n]*\bapply\b", re.sub(r"\\\n\s*", " ", r))]
    assert len(applying) == 1
    assert workflow["jobs"]["apply"]["steps"][steps_by_id(workflow["jobs"]["apply"])["apply"][0]]["run"] == applying[0]


def test_records_go_to_the_job_summary_through_apply_record(workflow):
    for job_name, record in (("plan", "plan"), ("apply", "apply")):
        steps = workflow["jobs"][job_name]["steps"]
        summary = [s for s in steps if "GITHUB_STEP_SUMMARY" in s.get("run", "")]
        assert len(summary) == 1
        assert summary[0]["run"].startswith(f"python tools/apply_record.py {record} ")
        assert summary[0]["if"] == "${{ !cancelled() }}"
