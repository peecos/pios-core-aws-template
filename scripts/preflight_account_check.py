#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


Runner = Callable[[list[str], dict[str, str]], subprocess.CompletedProcess[str]]
ACCOUNT_ID_PATTERN = re.compile(r"^\d{12}$")
REGION_PATTERN = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
HOMEBREW_EXPAT_LIB = Path("/opt/homebrew/opt/expat/lib")


@dataclass(frozen=True)
class PreflightResult:
    account_id: str
    arn: str
    user_id: str
    region: str
    profile: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "account_id": self.account_id,
            "arn": self.arn,
            "user_id": self.user_id,
            "region": self.region,
            "profile": self.profile,
        }


def default_runner(
    command: list[str],
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=False,
        capture_output=True,
        env=env,
        text=True,
    )


def aws_env(profile: str | None) -> dict[str, str]:
    env = os.environ.copy()
    if profile:
        env["AWS_PROFILE"] = profile
    if HOMEBREW_EXPAT_LIB.exists():
        existing_library_path = env.get("DYLD_LIBRARY_PATH")
        expat_path = str(HOMEBREW_EXPAT_LIB)
        env["DYLD_LIBRARY_PATH"] = (
            f"{expat_path}:{existing_library_path}"
            if existing_library_path
            else expat_path
        )
    return env


def run_aws_json(command: list[str], env: dict[str, str], runner: Runner) -> dict:
    completed = runner(command, env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"{' '.join(command)} failed: {completed.stderr.strip() or completed.stdout.strip()}"
        )
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{' '.join(command)} did not return JSON") from exc


def run_aws_text(command: list[str], env: dict[str, str], runner: Runner) -> str:
    completed = runner(command, env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"{' '.join(command)} failed: {completed.stderr.strip() or completed.stdout.strip()}"
        )
    return completed.stdout.strip()


def check_account(
    *,
    expected_account_id: str,
    expected_region: str,
    profile: str | None = None,
    runner: Runner = default_runner,
) -> PreflightResult:
    validate_expected_values(expected_account_id, expected_region)
    env = aws_env(profile)
    identity = run_aws_json(
        ["aws", "sts", "get-caller-identity", "--output", "json"],
        env,
        runner,
    )
    region = run_aws_text(["aws", "configure", "get", "region"], env, runner)

    account_id = identity.get("Account")
    arn = identity.get("Arn")
    user_id = identity.get("UserId")
    if not account_id or not arn or not user_id:
        raise RuntimeError("caller identity response is missing required fields")
    if account_id != expected_account_id:
        raise RuntimeError(
            f"unexpected AWS account: got {account_id}, expected {expected_account_id}"
        )
    if region != expected_region:
        raise RuntimeError(f"unexpected AWS region: got {region}, expected {expected_region}")

    return PreflightResult(
        account_id=account_id,
        arn=arn,
        user_id=user_id,
        region=region,
        profile=profile,
    )


def validate_expected_values(expected_account_id: str, expected_region: str) -> None:
    if not ACCOUNT_ID_PATTERN.fullmatch(expected_account_id):
        raise RuntimeError("expected AWS account id must be exactly 12 digits")
    if not REGION_PATTERN.fullmatch(expected_region):
        raise RuntimeError("expected AWS region must look like eu-north-1")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify active AWS identity and region before any CDK bootstrap/deploy.",
    )
    parser.add_argument("--expected-account-id", required=True)
    parser.add_argument("--expected-region", required=True)
    parser.add_argument("--profile")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        result = check_account(
            expected_account_id=args.expected_account_id,
            expected_region=args.expected_region,
            profile=args.profile,
        )
    except RuntimeError as exc:
        print(f"preflight failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result.as_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
