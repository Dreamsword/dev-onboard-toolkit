# Developer Onboard/Offboard Toolkit

A CLI tool for managing developer lifecycle in application databases across multi-account AWS environments. Fetches credentials from Secrets Manager, hashes passwords with bcrypt, and executes idempotent SQL — so onboarding a new dev or offboarding a departing one is a single command instead of a manual runbook.

## Why

Every SaaS app needs a way to create developer accounts in the application database (not just AWS SSO or GitHub — the actual app). This typically involves:

1. Creating a user row with a hashed password
2. Assigning an admin role
3. Adding org membership
4. Creating default settings rows
5. Repeating all of the above for dev AND prod

Then when someone leaves, you need to reverse it all without breaking referential integrity. Most teams do this manually with SQL snippets passed around in Slack. This tool codifies the process.

## Features

- **Idempotent operations** — Re-running onboard reactivates instead of duplicating; re-running offboard is a no-op
- **Secrets Manager integration** — DB credentials fetched at runtime, never stored locally
- **bcrypt password hashing** — Automatic venv setup for bcrypt on first run (zero manual dependency management)
- **Soft-delete offboarding** — User rows preserved for referential integrity, roles and settings cleaned up
- **Multi-environment** — Same tool targets dev, staging, or prod with a `--env` flag
- **Customizable SQL** — SQL templates live in `sql/` directory, easy to adapt to your schema

## Usage

```bash
# Onboard a new developer (creates user, admin role, org membership, settings)
./onboard.py onboard \
  --env dev \
  --profile DevProfile \
  --email jane@example.com \
  --first-name Jane \
  --last-name Doe \
  --password 'SecurePass123'

# Run again for prod
./onboard.py onboard \
  --env prod \
  --profile ProdProfile \
  --email jane@example.com \
  --first-name Jane \
  --last-name Doe \
  --password 'SecurePass123'

# Offboard a departing developer (soft-delete, remove roles/settings)
./onboard.py offboard \
  --env dev \
  --profile DevProfile \
  --email jane@example.com

./onboard.py offboard \
  --env prod \
  --profile ProdProfile \
  --email jane@example.com

# Elevate an existing user to admin
./onboard.py elevate \
  --env dev \
  --profile DevProfile \
  --email jane@example.com

# List active developers
./onboard.py list \
  --env dev \
  --profile DevProfile
```

## How It Works

```
./onboard.py onboard --env dev --email jane@example.com ...
     |
     ├── Hash password with bcrypt ($2b$10$...)
     │     └── Auto-creates .venv and installs bcrypt if needed
     |
     ├── Fetch DB credentials from AWS Secrets Manager
     │     └── aws secretsmanager get-secret-value --secret-id dev/backend/env
     |
     ├── Load SQL template from sql/onboard.sql
     │     └── Inject email, name, password_hash, url_slug
     |
     └── Execute via psql
           └── Idempotent: creates if new, reactivates if exists
```

## Repository Structure

```
dev-onboard-toolkit/
├── onboard.py          # CLI entry point (zero external deps except psql)
├── sql/
│   ├── onboard.sql     # Create/reactivate user with role and settings
│   ├── offboard.sql    # Soft-delete user, remove roles and settings
│   ├── elevate.sql     # Grant admin role to existing user
│   └── list.sql        # List active developers
└── .venv/              # Auto-created on first run (gitignored)
```

## Configuration

### Secrets Manager Setup

The tool expects DB credentials in Secrets Manager as a JSON secret:

```json
{
  "PG_HOST": "my-db.cluster-abc123.us-east-1.rds.amazonaws.com",
  "PG_PORT": "5432",
  "PG_DB": "myapp",
  "PG_USER": "admin",
  "PG_PASSWORD": "secret"
}
```

Update `SECRET_MAP` in `onboard.py` to match your secret naming:

```python
SECRET_MAP = {
    "dev":  "dev/backend/env",
    "staging": "staging/backend/env",
    "prod": "prod/backend/env",
}
```

### SQL Templates

The SQL files in `sql/` are templates with `{variable}` placeholders. Customize them to match your database schema:

- **`onboard.sql`** — Table names, column names, default values, role IDs
- **`offboard.sql`** — Which tables to clean up, soft-delete strategy
- **`elevate.sql`** — Role assignment logic
- **`list.sql`** — Query for active developers

The SQL uses `DO $$ ... $$` blocks for transactional execution with `RAISE NOTICE` for progress output.

## Prerequisites

| Tool | Purpose | Installation |
|---|---|---|
| AWS CLI | Fetch secrets | `brew install awscli` |
| psql | Execute SQL | `brew install libpq` |
| Python 3.9+ | CLI and bcrypt | Usually pre-installed |

bcrypt is installed automatically in a local `.venv` on first run — no manual pip install needed.

## Design Decisions

### Why SQL files instead of an ORM?

SQL templates are explicit, auditable, and schema-agnostic. An ORM would require models that mirror the application's schema (a maintenance burden for a DevOps tool). Raw SQL with `RAISE NOTICE` also gives clear progress output during execution.

### Why bcrypt in a venv instead of requiring it globally?

DevOps engineers shouldn't need to manage Python packages on their workstation for a one-off tool. The auto-venv pattern means `./onboard.py` just works on any Mac with Python 3.9+ — no setup instructions beyond "clone and run."

### Why soft-delete instead of hard delete?

Application databases have referential integrity. A user who created posts, comments, or other content can't be hard-deleted without cascading deletes or orphaned foreign keys. Soft-delete (active=false, blocked=true) preserves data integrity while preventing login.

### Why Secrets Manager instead of a .env file?

DB credentials rotate, and storing them locally is a security risk. Secrets Manager ensures the tool always uses current credentials and leverages AWS SSO for authentication — no long-lived credentials on disk.

## License

MIT
