import pytest

from apply import Refused, check_args, check_caller, parse_args


def args(*argv):
    return parse_args(list(argv))


def test_bootstrap_is_allowed_on_the_owners_machine():
    assert check_args(args("bootstrap/ci"), {}) == "bootstrap/ci"


def test_windows_separators_are_accepted():
    assert check_args(args("bootstrap\\ci\\"), {}) == "bootstrap/ci"


@pytest.mark.parametrize("var", ["CI", "GITHUB_ACTIONS", "CODEBUILD_BUILD_ID"])
def test_refuses_inside_ci(var):
    with pytest.raises(Refused):
        check_args(args("bootstrap/ci"), {var: "true"})


def test_refuses_unknown_root():
    with pytest.raises(Refused):
        check_args(args("examples/github-oidc"), {})


def test_lab_needs_a_break_glass_reason():
    with pytest.raises(Refused):
        check_args(args("infra/lab"), {})
    with pytest.raises(Refused):
        check_args(args("infra/lab", "--break-glass", "down"), {})
    assert check_args(args("infra/lab", "--break-glass", "pipeline down: quota"), {}) == "infra/lab"


def test_break_glass_is_not_for_bootstrap():
    with pytest.raises(Refused):
        check_args(args("bootstrap/ci", "--break-glass", "no reason to use it here"), {})


@pytest.mark.parametrize("arn", [
    "arn:aws:sts::123456789012:assumed-role/rl-ci-apply/AWSCodeBuild-1",
    "arn:aws:iam::123456789012:role/rl/ci/rl-ci-plan",
])
def test_refuses_pipeline_roles(arn):
    with pytest.raises(Refused):
        check_caller(arn)


def test_accepts_an_admin_user():
    check_caller("arn:aws:iam::123456789012:user/admin")
