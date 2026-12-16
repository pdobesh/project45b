import io
import json
import urllib.error

import pytest

import pr_comment
from drift_issue import BOT, MARKER, TITLE, build_report, issue_body, main, state

ACCOUNT = "123456789012"
SHA = "0123456789abcdef0123456789abcdef01234567"
ENV = {
    "GITHUB_TOKEN": "token-value",
    "GITHUB_REPOSITORY": "pdobesh/project45b",
    "GITHUB_API_URL": "https://api.github.com",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_SHA": SHA,
    "MASK_ACCOUNT_ID": ACCOUNT,
}
STATS = {
    "summary": "0 to add, 1 to change, 0 to destroy",
    "cost": "no charge expected at this size (x)",
    "counts": {},
    "types": {},
    "changes": [{"action": "update", "address": 'aws_ssm_parameter.demo["revision"]'}],
}
API = "https://api.github.com/repos/pdobesh/project45b"


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeGitHub:
    """Records the API calls; serves a fixed list of open issues."""

    def __init__(self, issues=None, fail_with=None):
        self.issues = issues or []
        self.fail_with = fail_with
        self.calls = []

    def __call__(self, request, timeout):
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.get_method(), request.full_url, body, dict(request.header_items())))
        if self.fail_with:
            raise urllib.error.HTTPError(request.full_url, self.fail_with, "error", {}, None)
        if request.get_method() == "GET":
            page = int(request.full_url.rsplit("page=", 1)[1])
            data = self.issues[(page - 1) * 100:page * 100]
        elif request.full_url.endswith("/comments"):
            data = {"id": 99, "html_url": "https://github.com/pdobesh/project45b/issues/5#issuecomment-99"}
        else:
            data = {"number": 42, "html_url": "https://github.com/pdobesh/project45b/issues/42"}
        return FakeResponse(json.dumps(data).encode())


@pytest.fixture
def github(monkeypatch):
    def install(**kwargs):
        fake = FakeGitHub(**kwargs)
        monkeypatch.setattr(pr_comment.urllib.request, "urlopen", fake)
        return fake
    return install


def write_inputs(tmp_path, stats=STATS):
    stats_file = tmp_path / "stats.json"
    stats_file.write_text(json.dumps(stats), encoding="utf-8")
    return ["--stats", str(stats_file)]


def drift_issue_on_page_two():
    return [
        {"number": 1, "user": {"login": "someone"}, "body": MARKER + "\nforged"},
        {"number": 2, "user": {"login": BOT}, "body": MARKER + "\npull request", "pull_request": {}},
        *[{"number": 10 + i, "user": {"login": BOT}, "body": "other issue"} for i in range(98)],
        {"number": 5, "user": {"login": BOT}, "body": MARKER + "\nearlier drift"},
    ]


@pytest.mark.parametrize("init_code, plan_code, expected", [
    ("0", "0", "clean"),
    ("0", "2", "drift"),
    ("0", "1", "failed"),
    ("1", "", "failed"),
    ("", "", "failed"),
])
def test_state(init_code, plan_code, expected):
    assert state(init_code, plan_code) == expected


def test_drift_report_lists_the_resources_and_how_to_restore():
    report = build_report("0", "2", STATS, ENV)
    assert "**Result:** Drift. Restoring the configuration would be: 0 to add, 1 to change, 0 to destroy." in report
    assert f"commit `{SHA[:12]}` of `main`" in report
    assert "(https://github.com/pdobesh/project45b/actions/runs/4242/attempts/1)" in report
    assert '| update | `aws_ssm_parameter.demo["revision"]` |' in report
    assert "run `terraform-apply` on `main`" in report and "approval in environment `lab`" in report
    assert "masked output of init and plan is in the job log" in report
    assert "<details" not in report and "```" not in report


def test_clean_and_failed_reports():
    clean = build_report("0", "0", STATS, ENV)
    assert "No drift" in clean and "| update |" not in clean and "job log" not in clean
    failed = build_report("1", "", None, ENV)
    assert "The check failed, so drift is unknown: `terraform init` failed (exit code 1)." in failed
    assert "job log of the run linked above" in failed


def test_opens_an_issue_on_drift_and_masks_the_whole_body(tmp_path, github):
    fake = github()
    stats = {**STATS, "changes": [{"action": "update", "address": f'aws_ssm_parameter.x["{ACCOUNT}"]'},
                                  {"action": "delete", "address": 'aws_ssm_parameter.x["111122223333"]'}]}
    assert main(["--init-code", "0", "--plan-code", "2", *write_inputs(tmp_path, stats)], ENV) == 0
    assert [c[0] for c in fake.calls] == ["GET", "POST"]
    method, url, body, headers = fake.calls[-1]
    assert url == f"{API}/issues"
    assert body["title"] == TITLE and body["body"].startswith(MARKER + "\n")
    assert ACCOUNT not in body["body"] and "111122223333" not in body["body"]
    assert 'aws_ssm_parameter.x["<account-id>"]' in body["body"]
    assert headers["Authorization"] == "Bearer token-value"
    # Only issues created by the bot are listed, so issues filed by others cannot hide it.
    assert fake.calls[0][1] == f"{API}/issues?state=open&creator=github-actions%5Bbot%5D&per_page=100&page=1"


def test_comments_only_on_its_own_open_issue(tmp_path, github):
    fake = github(issues=drift_issue_on_page_two())
    assert main(["--init-code", "0", "--plan-code", "2", *write_inputs(tmp_path)], ENV) == 0
    assert [c[0] for c in fake.calls] == ["GET", "GET", "POST"]
    assert fake.calls[-1][1] == f"{API}/issues/5/comments"
    assert not fake.calls[-1][2]["body"].startswith(MARKER)


def test_no_drift_comments_on_an_open_issue_and_never_opens_one(tmp_path, github):
    fake = github(issues=drift_issue_on_page_two())
    assert main(["--init-code", "0", "--plan-code", "0", *write_inputs(tmp_path)], ENV) == 0
    assert fake.calls[-1][:2] == ("POST", f"{API}/issues/5/comments")
    assert "No drift" in fake.calls[-1][2]["body"]

    fake = github()
    assert main(["--init-code", "0", "--plan-code", "0", *write_inputs(tmp_path)], ENV) == 0
    assert [c[0] for c in fake.calls] == ["GET"]


def test_a_failed_check_opens_an_issue_too(tmp_path, github):
    fake = github()
    assert main(["--init-code", "1", "--stats", str(tmp_path / "none.json")], ENV) == 0
    method, url, body, _ = fake.calls[-1]
    assert (method, url) == ("POST", f"{API}/issues")
    assert "The check failed" in body["body"] and "job log" in body["body"]


def test_issue_body_explains_the_one_issue_rule():
    assert issue_body("report\n").startswith(MARKER + "\nreport\n")
    assert "later checks add comments here" in issue_body("x")


def test_api_errors_fail_without_printing_the_token(tmp_path, github, capsys):
    github(fail_with=403)
    assert main(["--init-code", "0", "--plan-code", "2", *write_inputs(tmp_path)], ENV) == 1
    err = capsys.readouterr().err
    assert "returned 403" in err and "token-value" not in err


@pytest.mark.parametrize("args, env, message", [
    (["--plan-code", "2;rm"], ENV, "exit codes"),
    (["--init-code", "1234"], ENV, "exit codes"),
    (["--plan-code", "2"], {**ENV, "MASK_ACCOUNT_ID": "123"}, "12 digits"),
    (["--plan-code", "2"], {**ENV, "GITHUB_TOKEN": ""}, "GITHUB_TOKEN"),
    (["--plan-code", "2"], {**ENV, "GITHUB_API_URL": "http://api.github.com"}, "https"),
    (["--plan-code", "2"], {**ENV, "GITHUB_REPOSITORY": "x"}, "GITHUB_REPOSITORY"),
])
def test_refusals(tmp_path, github, capsys, args, env, message):
    fake = github()
    assert main([*args, *write_inputs(tmp_path)], env) in (1, 2)
    assert message in capsys.readouterr().err
    assert fake.calls == []
