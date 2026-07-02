import json
import subprocess

import pytest

from scripts.preflight_account_check import aws_env, check_account


def completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return subprocess.CompletedProcess(
        args=["aws"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def fake_runner(command, env):
    if command[:3] == ["aws", "sts", "get-caller-identity"]:
        return completed(
            json.dumps(
                {
                    "Account": "123456789012",
                    "Arn": "arn:aws:iam::123456789012:user/test",
                    "UserId": "AIDAEXAMPLE",
                }
            )
        )
    if command[:4] == ["aws", "configure", "get", "region"]:
        return completed("eu-north-1\n")
    raise AssertionError(f"unexpected command: {command}")


def test_check_account_returns_identity_when_expected_values_match() -> None:
    result = check_account(
        expected_account_id="123456789012",
        expected_region="eu-north-1",
        profile="pios-pilot",
        runner=fake_runner,
    )

    assert result.account_id == "123456789012"
    assert result.region == "eu-north-1"
    assert result.profile == "pios-pilot"


def test_aws_env_sets_profile_and_homebrew_expat_path() -> None:
    env = aws_env("pios-pilot")

    assert env["AWS_PROFILE"] == "pios-pilot"
    if "DYLD_LIBRARY_PATH" in env:
        assert "/opt/homebrew/opt/expat/lib" in env["DYLD_LIBRARY_PATH"]


def test_check_account_rejects_wrong_account() -> None:
    with pytest.raises(RuntimeError, match="unexpected AWS account"):
        check_account(
            expected_account_id="999999999999",
            expected_region="eu-north-1",
            runner=fake_runner,
        )


def test_check_account_rejects_wrong_region() -> None:
    with pytest.raises(RuntimeError, match="unexpected AWS region"):
        check_account(
            expected_account_id="123456789012",
            expected_region="us-east-1",
            runner=fake_runner,
        )


def test_check_account_surfaces_aws_cli_errors() -> None:
    def failing_runner(command, env):
        return completed(stderr="Unable to locate credentials", returncode=255)

    with pytest.raises(RuntimeError, match="Unable to locate credentials"):
        check_account(
            expected_account_id="123456789012",
            expected_region="eu-north-1",
            runner=failing_runner,
        )


def test_check_account_rejects_malformed_expected_account_before_aws_call() -> None:
    def forbidden_runner(command, env):
        raise AssertionError("AWS CLI should not be called")

    with pytest.raises(RuntimeError, match="12 digits"):
        check_account(
            expected_account_id="12345",
            expected_region="eu-north-1",
            runner=forbidden_runner,
        )


def test_check_account_rejects_malformed_expected_region_before_aws_call() -> None:
    def forbidden_runner(command, env):
        raise AssertionError("AWS CLI should not be called")

    with pytest.raises(RuntimeError, match="region"):
        check_account(
            expected_account_id="123456789012",
            expected_region="north",
            runner=forbidden_runner,
        )
