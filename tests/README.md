# Tests

The suite exercises the active application API, the legacy data migration, and its supporting libraries. Module and test file names follow `snake_case`.

- `test_security_flow.py`: owner and application isolation, key rotation, TOTP, delivered challenges, replay protection and failure behavior, using SQLite and a fake Redis.
- `test_real_redis.py`: expiration and concurrent single-use behavior against a real Redis server.
- `test_legacy_migration.py`: read-only dry run and idempotent application migration.
- `test_integration_sqlite.py`: owner and authentication persistence.
- `controllers/`, `lib/`, `routes/` and `utils/`: focused component tests.

Install the development dependencies and run all checks:

```sh
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
mypy
TEST_REDIS_URL=redis://localhost:6379/15 DATABASE_URL=sqlite:// ENV=test pytest
```

Real Redis tests are skipped if `TEST_REDIS_URL` is absent; CI starts Redis and sets that variable. Those tests use unique keys and clean up only their own data. Delivery-provider tests mock Twilio and Resend: validate actual provider credentials and delivery in a staging environment.
