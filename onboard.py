#!/usr/bin/env python3
"""
Developer Onboard/Offboard CLI

Manages developer lifecycle in application databases across environments.
Fetches DB credentials from AWS Secrets Manager, hashes passwords with bcrypt,
and executes idempotent SQL for onboarding, offboarding, and role elevation.

Usage:
    ./onboard.py onboard --env dev --profile MyProfile \
        --email dev@example.com --first-name Jane --last-name Doe --password 'SecurePass123'

    ./onboard.py offboard --env prod --profile MyProfile \
        --email dev@example.com

    ./onboard.py elevate --env dev --profile MyProfile \
        --email dev@example.com

    ./onboard.py list --env dev --profile MyProfile

All operations are idempotent — safe to re-run.

Requirements:
    - AWS CLI configured with SSO profiles
    - psql (PostgreSQL client) installed
    - Python 3.9+
    - bcrypt (auto-installed in .venv on first run)
"""

from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Map environment names to Secrets Manager secret IDs
# Customize these to match your secret naming convention
SECRET_MAP = {
    "dev":  "dev/backend/env",
    "staging": "staging/backend/env",
    "prod": "prod/backend/env",
}

# Secret JSON key mapping (how your secret stores PG connection details)
SECRET_KEYS = {
    "host":     "PG_HOST",
    "port":     "PG_PORT",
    "database": "PG_DB",
    "user":     "PG_USER",
    "password": "PG_PASSWORD",
}

DEFAULT_REGION = "us-east-1"
VENV_DIR = Path(__file__).resolve().parent / ".venv"
SQL_DIR = Path(__file__).resolve().parent / "sql"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def die(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def run_cmd(cmd: list, env: dict = None, capture: bool = False,
            timeout: int = 30) -> tuple:
    """Run a command and return (returncode, stdout, stderr)."""
    kwargs = {"timeout": timeout}
    if capture:
        kwargs["capture_output"] = True
        kwargs["text"] = True
    if env:
        kwargs["env"] = env
    try:
        result = subprocess.run(cmd, **kwargs)
        if capture:
            return result.returncode, result.stdout, result.stderr
        return result.returncode, "", ""
    except subprocess.TimeoutExpired:
        return 1, "", "Command timed out"
    except FileNotFoundError:
        return 1, "", f"Command not found: {cmd[0]}"


# ---------------------------------------------------------------------------
# bcrypt - auto-managed venv
# ---------------------------------------------------------------------------

def ensure_bcrypt() -> str:
    """Ensure bcrypt is available. Returns path to python with bcrypt."""
    # Try system python first
    rc, _, _ = run_cmd(
        [sys.executable, "-c", "import bcrypt"],
        capture=True, timeout=5
    )
    if rc == 0:
        return sys.executable

    # Try existing venv
    venv_python = VENV_DIR / "bin" / "python3"
    if venv_python.exists():
        rc, _, _ = run_cmd(
            [str(venv_python), "-c", "import bcrypt"],
            capture=True, timeout=5
        )
        if rc == 0:
            return str(venv_python)

    # Create venv and install bcrypt
    print("Setting up bcrypt in .venv (one-time)...")
    rc, _, err = run_cmd(
        [sys.executable, "-m", "venv", str(VENV_DIR)],
        capture=True, timeout=30
    )
    if rc != 0:
        die(f"Failed to create venv: {err}")

    pip = VENV_DIR / "bin" / "pip"
    rc, _, err = run_cmd(
        [str(pip), "install", "-q", "bcrypt"],
        capture=True, timeout=60
    )
    if rc != 0:
        die(f"Failed to install bcrypt: {err}")

    print("bcrypt installed successfully.\n")
    return str(venv_python)


def hash_password(password: str) -> str:
    """Hash a password with bcrypt ($2b$10$)."""
    python_bin = ensure_bcrypt()
    script = (
        "import bcrypt, sys; "
        "print(bcrypt.hashpw(sys.argv[1].encode(), "
        "bcrypt.gensalt(rounds=10)).decode())"
    )
    rc, out, err = run_cmd(
        [python_bin, "-c", script, password],
        capture=True, timeout=10
    )
    if rc != 0:
        die(f"bcrypt hashing failed: {err}")
    return out.strip()


# ---------------------------------------------------------------------------
# AWS Secrets Manager
# ---------------------------------------------------------------------------

def fetch_db_credentials(env: str, profile: str, region: str) -> dict:
    """Fetch PostgreSQL connection details from Secrets Manager."""
    secret_name = SECRET_MAP.get(env)
    if not secret_name:
        die(f"Unknown environment: {env}. "
            f"Valid: {', '.join(SECRET_MAP.keys())}")

    print(f"Fetching credentials from: {secret_name}")
    rc, out, err = run_cmd(
        ["aws", "secretsmanager", "get-secret-value",
         "--secret-id", secret_name,
         "--profile", profile,
         "--region", region,
         "--query", "SecretString",
         "--output", "text"],
        capture=True, timeout=15
    )
    if rc != 0:
        die(f"Failed to fetch secret: {err.strip()}")

    secret = json.loads(out.strip())
    return {
        "host":     secret[SECRET_KEYS["host"]],
        "port":     secret.get(SECRET_KEYS["port"], "5432"),
        "database": secret[SECRET_KEYS["database"]],
        "user":     secret[SECRET_KEYS["user"]],
        "password": secret[SECRET_KEYS["password"]],
    }


# ---------------------------------------------------------------------------
# SQL execution
# ---------------------------------------------------------------------------

def execute_sql(creds: dict, sql: str) -> None:
    """Execute SQL against the application database."""
    env = os.environ.copy()
    env["PGPASSWORD"] = creds["password"]
    cmd = [
        "psql",
        "-h", creds["host"],
        "-p", creds["port"],
        "-U", creds["user"],
        "-d", creds["database"],
        "-v", "ON_ERROR_STOP=1",
        "-c", sql,
    ]
    proc = subprocess.Popen(cmd, env=env)
    proc.communicate()
    if proc.returncode != 0:
        die(f"SQL execution failed (exit {proc.returncode})")


def load_sql(filename: str) -> str:
    """Load SQL from the sql/ directory."""
    path = SQL_DIR / filename
    if not path.exists():
        die(f"SQL file not found: {path}")
    return path.read_text()


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def do_onboard(env: str, profile: str, region: str,
               email: str, first_name: str, last_name: str,
               password: str) -> None:
    """Onboard a developer into the application database."""
    print(f"\n{'='*60}")
    print(f"  Developer Onboarding - {env.upper()}")
    print(f"{'='*60}")
    print(f"  Email:   {email}")
    print(f"  Name:    {first_name} {last_name}")
    print(f"  Profile: {profile}")
    print(f"{'='*60}\n")

    pw_hash = hash_password(password)
    creds = fetch_db_credentials(env, profile, region)
    print(f"Connecting to: {creds['host']}:{creds['port']}/{creds['database']}")

    url_slug = f"{first_name}-{last_name}".lower().strip()
    url_slug = re.sub(r'[^a-z0-9-]', '-', url_slug)

    sql = load_sql("onboard.sql").format(
        email=email,
        first_name=first_name,
        last_name=last_name,
        password_hash=pw_hash,
        url_slug=url_slug,
    )
    execute_sql(creds, sql)
    print(f"\nOnboarding complete: {email} ({env})")


def do_offboard(env: str, profile: str, region: str, email: str) -> None:
    """Offboard a developer from the application database."""
    print(f"\n{'='*60}")
    print(f"  Developer Offboarding - {env.upper()}")
    print(f"{'='*60}")
    print(f"  Email:   {email}")
    print(f"  Profile: {profile}")
    print(f"{'='*60}\n")

    creds = fetch_db_credentials(env, profile, region)
    print(f"Connecting to: {creds['host']}:{creds['port']}/{creds['database']}")

    sql = load_sql("offboard.sql").format(email=email)
    execute_sql(creds, sql)
    print(f"\nOffboarding complete: {email} ({env})")


def do_elevate(env: str, profile: str, region: str, email: str) -> None:
    """Elevate a developer to admin role."""
    print(f"\n{'='*60}")
    print(f"  Developer Elevation - {env.upper()}")
    print(f"{'='*60}")
    print(f"  Email:   {email}")
    print(f"  Profile: {profile}")
    print(f"{'='*60}\n")

    creds = fetch_db_credentials(env, profile, region)
    print(f"Connecting to: {creds['host']}:{creds['port']}/{creds['database']}")

    sql = load_sql("elevate.sql").format(email=email)
    execute_sql(creds, sql)
    print(f"\nElevation complete: {email} ({env})")


def do_list(env: str, profile: str, region: str) -> None:
    """List active developers in the application database."""
    creds = fetch_db_credentials(env, profile, region)
    sql = load_sql("list.sql")
    execute_sql(creds, sql)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Developer onboard/offboard CLI for application databases"
    )
    sub = parser.add_subparsers(dest="action", help="Action to perform")

    # Onboard
    onboard = sub.add_parser("onboard", help="Create or reactivate a developer")
    onboard.add_argument("--env", required=True, choices=SECRET_MAP.keys())
    onboard.add_argument("--profile", required=True, help="AWS SSO profile")
    onboard.add_argument("--email", required=True)
    onboard.add_argument("--first-name", required=True, dest="first_name")
    onboard.add_argument("--last-name", required=True, dest="last_name")
    onboard.add_argument("--password", required=True,
                         help="App password (will be bcrypt hashed)")
    onboard.add_argument("--region", default=DEFAULT_REGION)

    # Offboard
    offboard = sub.add_parser("offboard", help="Deactivate a developer")
    offboard.add_argument("--env", required=True, choices=SECRET_MAP.keys())
    offboard.add_argument("--profile", required=True, help="AWS SSO profile")
    offboard.add_argument("--email", required=True)
    offboard.add_argument("--region", default=DEFAULT_REGION)

    # Elevate
    elevate = sub.add_parser("elevate", help="Grant admin role to a developer")
    elevate.add_argument("--env", required=True, choices=SECRET_MAP.keys())
    elevate.add_argument("--profile", required=True, help="AWS SSO profile")
    elevate.add_argument("--email", required=True)
    elevate.add_argument("--region", default=DEFAULT_REGION)

    # List
    ls = sub.add_parser("list", help="List active developers")
    ls.add_argument("--env", required=True, choices=SECRET_MAP.keys())
    ls.add_argument("--profile", required=True, help="AWS SSO profile")
    ls.add_argument("--region", default=DEFAULT_REGION)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if not args.action:
        parser.print_help()
        sys.exit(1)

    if args.action == "onboard":
        do_onboard(args.env, args.profile, args.region,
                   args.email, args.first_name, args.last_name, args.password)
    elif args.action == "offboard":
        do_offboard(args.env, args.profile, args.region, args.email)
    elif args.action == "elevate":
        do_elevate(args.env, args.profile, args.region, args.email)
    elif args.action == "list":
        do_list(args.env, args.profile, args.region)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        die("Interrupted", code=130)
