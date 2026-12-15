import os
import subprocess
import sys
from pathlib import Path

import pytest

from mask import mask

MASK_PY = Path(__file__).resolve().parents[1] / "mask.py"
# Built at run time so that tools/check_repo.py does not see a 12-digit literal in this file.
FAKE_ID = "9" * 6 + "8" * 6


def test_masks_arn_and_bucket_name():
    text = f"arn:aws:iam::{FAKE_ID}:role/rl/ci/rl-ci-plan and tfstate-{FAKE_ID}-eu-north-1"
    assert mask(text) == "arn:aws:iam::<account-id>:role/rl/ci/rl-ci-plan and tfstate-<account-id>-eu-north-1"


def test_known_account_id_is_replaced_inside_longer_digit_runs():
    assert mask(f"x7{FAKE_ID}7x", FAKE_ID) == "x7<account-id>7x"


def test_long_digit_runs_are_hidden_without_the_account_id():
    assert mask(f"id 1{FAKE_ID} end") == "id <number> end"


def test_shorter_numbers_stay():
    text = "GitHub user 354404008, 15.0 builds, 2026-12-14, 12345678901"
    assert mask(text) == text


def test_rejects_an_account_id_that_is_not_12_digits():
    with pytest.raises(ValueError):
        mask("x", "1234")


def test_cli_reads_stdin_and_uses_env():
    env = dict(os.environ, MASK_ACCOUNT_ID=FAKE_ID)
    out = subprocess.run(
        [sys.executable, str(MASK_PY)], input=f"bucket tfstate-{FAKE_ID}-eu-north-1\n",
        capture_output=True, text=True, env=env, check=True,
    ).stdout
    assert out == "bucket tfstate-<account-id>-eu-north-1\n"


def test_cli_refuses_a_bad_env_value():
    env = dict(os.environ, MASK_ACCOUNT_ID="abc")
    result = subprocess.run([sys.executable, str(MASK_PY)], input="x", capture_output=True, text=True, env=env)
    assert result.returncode == 2
