import json
from datetime import datetime, timezone

import pytest

from apply_record import main

ACCOUNT = "123456789012"
SHA = "0123456789abcdef0123456789abcdef01234567"
KEY = f"project45b/plans/{SHA}-4242-1.tfplan"
HASH = "ab" * 32
ENV = {
    "GITHUB_SHA": SHA,
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_REPOSITORY": "pdobesh/project45b",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_EVENT_NAME": "push",
    "MASK_ACCOUNT_ID": ACCOUNT,
}
STATS = {
    "summary": "4 to add, 0 to change, 0 to destroy",
    "cost": "no charge expected at this size (x)",
    "counts": {}, "types": {},
    "changes": [{"action": "create", "address": 'aws_ssm_parameter.demo["message"]'}],
}
NOW = datetime(2026, 12, 15, 20, 1, 2, tzinfo=timezone.utc)


@pytest.fixture
def files(tmp_path):
    log = tmp_path / "tf.log"
    log.write_text(f"arn:aws:ssm:eu-north-1:{ACCOUNT}:parameter/rl/lab/demo/message\nApply complete!\n",
                   encoding="utf-8")
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps(STATS), encoding="utf-8")
    return str(log), str(stats)


def run(argv, capsys, env=ENV):
    code = main(argv, env=dict(env), now=NOW)
    out = capsys.readouterr()
    return code, out.out, out.err


def plan_args(files, code="2", key=KEY, sha=HASH):
    log, stats = files
    return ["plan", "--init-code", "0", "--plan-code", code, "--log", log, "--stats", stats,
            "--key", key, "--sha256", sha]


def apply_args(files, download="0", hash_check="success", apply="0", delete="0"):
    log, stats = files
    return ["apply", "--init-code", "0", "--download-code", download, "--hash-check", hash_check,
            "--apply-code", apply, "--delete-code", delete, "--log", log, "--stats", stats,
            "--key", KEY, "--sha256", HASH]


def test_plan_record_with_changes_names_the_file_and_hash(files, capsys):
    code, out, _ = run(plan_args(files), capsys)
    assert code == 0
    assert "**Result:** Plan: 4 to add, 0 to change, 0 to destroy. The apply job waits for approval" in out
    assert f"`{KEY}`" in out and f"`{HASH}`" in out
    assert f"`{SHA}`" in out
    assert "/actions/runs/4242/attempts/1" in out
    assert '- create `aws_ssm_parameter.demo["message"]`' in out
    assert "Approve only the change shown here" in out
    assert ACCOUNT not in out and "<account-id>" in out


def test_plan_record_without_changes(files, capsys):
    code, out, _ = run(plan_args(files, code="0", key="", sha=""), capsys)
    assert code == 0
    assert "No changes. The apply job is skipped and no approval is asked." in out
    assert "Plan file" not in out and "Approve only" not in out


def test_plan_record_when_the_upload_failed(files, capsys):
    code, out, _ = run(plan_args(files, key="", sha=""), capsys)
    assert code == 0
    assert "not uploaded: the apply job does not run" in out
    assert "Approve only" not in out


@pytest.mark.parametrize("init, plan, expected", [
    ("1", "", "`terraform init` failed (exit code 1)."),
    ("0", "1", "`terraform plan` failed (exit code 1)."),
    ("", "", "stopped before `terraform init`"),
])
def test_plan_record_failures_open_the_output(files, capsys, init, plan, expected):
    log, stats = files
    code, out, _ = run(["plan", "--init-code", init, "--plan-code", plan, "--log", log], capsys)
    assert code == 0
    assert expected in out
    assert "<details open>" in out


def test_apply_record_after_a_good_apply(files, capsys):
    code, out, _ = run(apply_args(files), capsys)
    assert code == 0
    assert "### terraform-apply: apply record of `infra/lab`" in out
    assert "**Result:** Applied." in out
    assert "| Time (UTC) | 2026-12-15T20:01:02Z |" in out
    assert f"`{HASH}`, checked before the apply" in out
    assert f"`{KEY}`, deleted after the apply" in out
    assert "| Changes | 4 to add, 0 to change, 0 to destroy |" in out
    assert '- create `aws_ssm_parameter.demo["message"]`' in out
    assert "<details>" in out and "<details open>" not in out
    assert ACCOUNT not in out


@pytest.mark.parametrize("kwargs, result, extra", [
    ({"hash_check": "failure", "apply": ""}, "does not match the SHA-256", "**mismatch**, nothing applied"),
    ({"download": "1", "hash_check": "skipped", "apply": ""}, "could not be downloaded (exit code 1)", "not checked"),
    ({"apply": "1", "delete": ""}, "`terraform apply` failed (exit code 1)", "kept: the apply did not succeed"),
    ({"delete": "1"}, "Applied.", "**not deleted** (exit code 1)"),
])
def test_apply_record_reports_each_failure(files, capsys, kwargs, result, extra):
    code, out, _ = run(apply_args(files, **kwargs), capsys)
    assert code == 0
    assert result in out
    assert extra in out


def test_apply_record_when_init_failed(files, capsys):
    log, _ = files
    code, out, _ = run(["apply", "--init-code", "1", "--log", log, "--key", KEY, "--sha256", HASH], capsys)
    assert code == 0
    assert "Not applied: `terraform init` failed (exit code 1)." in out
    assert "<details open>" in out


@pytest.mark.parametrize("argv_change, message", [
    (("--key", KEY, "--key", "project45b/lab/terraform.tfstate"), "--key"),
    (("--key", KEY, "--key", f"project45b/plans/{SHA}-4242-1.tfplan/../x"), "--key"),
    (("--sha256", HASH, "--sha256", "AB" * 32), "--sha256"),
    (("--apply-code", "0", "--apply-code", "0; rm"), "--apply-code"),
    (("--hash-check", "success", "--hash-check", "ok"), "--hash-check"),
])
def test_bad_arguments_are_refused(files, capsys, argv_change, message):
    old_flag, old_value, new_flag, new_value = argv_change
    argv = apply_args(files)
    index = argv.index(old_flag)
    assert argv[index + 1] == old_value
    argv[index:index + 2] = [new_flag, new_value]
    code, out, err = run(argv, capsys)
    assert code == 2
    assert out == ""
    assert message in err


def test_bad_mask_account_id_is_refused(files, capsys):
    code, out, err = run(apply_args(files), capsys, env={**ENV, "MASK_ACCOUNT_ID": "12345"})
    assert code == 2 and out == ""
    assert "MASK_ACCOUNT_ID" in err


def test_missing_log_and_stats_still_write_a_record(tmp_path, capsys):
    code, out, _ = run(["apply", "--log", str(tmp_path / "none.log"), "--stats", str(tmp_path / "none.json")],
                       capsys, env={})
    assert code == 0
    assert "_No output was captured._" in out
    assert "| Commit | unknown |" in out and "| Workflow run | unknown |" in out


def test_the_record_holds_no_plan_values(files, tmp_path, capsys):
    # plan_stats.py drops values; the record must not reintroduce anything from stats beyond its fields.
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps({**STATS, "secret": "value-that-must-not-leave-the-plan"}), encoding="utf-8")
    log, _ = files
    code, out, _ = run(["plan", "--plan-code", "2", "--log", log, "--stats", str(stats),
                        "--key", KEY, "--sha256", HASH], capsys)
    assert code == 0
    assert "value-that-must-not-leave-the-plan" not in out


def test_masks_long_numbers_in_the_log(tmp_path, capsys):
    log = tmp_path / "tf.log"
    log.write_text("id 1234567890123456 and 111122223333\n", encoding="utf-8")
    code, out, _ = run(["plan", "--plan-code", "1", "--log", str(log)], capsys, env={})
    assert code == 0
    assert "1234567890123456" not in out and "111122223333" not in out
    assert "<number>" in out and "<account-id>" in out
