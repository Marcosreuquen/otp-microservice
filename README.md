# OTP microservice

A multi-tenant OTP service for application backends. Application owners manage their integrations; end users interact with their own application and do not need an owner account here. The application backend remains responsible for verifying the user's identity, securing its integration credentials and creating its own session after a successful OTP verification.

## Actors and trust boundaries

1. The **owner** signs up, logs in and creates an application using the owner JWT.
2. The owner receives an application ID and an API key once, and configures them in the **application backend**. They must never be embedded in browser or mobile code.
3. The backend authenticates with `X-App-ID` and `X-API-Key`, and identifies its end user with its own stable `external_user_id`. Identifiers are scoped to the application.
4. The service enrolls and verifies TOTP or sends and verifies a short-lived challenge. It returns a result to the backend; it does not issue the end user's application session.

A backend must authenticate the end user or otherwise authorize each enrollment, reset, destination change and challenge request. Possession of application credentials alone does not prove end-user identity. Secure the integration with TLS. Returning a successful OTP result does not by itself establish that an entire login is MFA or phishing-resistant.

## Local setup

Requires Python 3.12, Docker, PostgreSQL and Redis. Keep `.env` private.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp -n .env.example .env
# Set a strong random SECRET_KEY, the environment values and provider credentials.
# Generate OTP_ENCRYPTION_KEY once with: python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
docker compose up -d db redis
ENV=local REDIS_URL=redis://127.0.0.1:6379/0 uvicorn app.main:app --reload
```

Keep `OTP_ENCRYPTION_KEY` stable and backed up securely: losing or changing it makes previously enrolled TOTP secrets unreadable. Redis is required for login throttling, OTP rate limiting, expiration and replay protection; protected operations return 503 when it is unavailable. The service never drops tables at startup.

**Existing PostgreSQL Docker installations:** Compose now uses a named volume. Before recreating an old database container, back up its data with `pg_dump` and restore it into the new volume. Do not remove the old container or its anonymous volume until the restore is verified. Starting a new volume without restoration creates an empty database.

OpenAPI documentation is available at `/docs`; `/health/` checks PostgreSQL and Redis. Cross-origin browser access is disabled by default; set `CORS_ALLOWED_ORIGINS` to a comma-separated list of allowed owner-console origins if needed.

## API

Owner operations use `Authorization: Bearer <owner-token>`:

| Operation | Route |
| --- | --- |
| Create owner / sign in | `POST /api/auth/`, `POST /api/auth/login` |
| Create / list applications | `POST /api/app/`, `GET /api/app/` |
| Inspect / update / delete application | `GET`, `PUT`, `DELETE /api/app/{app_id}` |
| Rotate application API key | `PUT /api/app/{app_id}/api-key` |

The create and rotate responses include `api_key` only once. Store it in the application's secret manager. Rotation immediately invalidates the previous key. Owner tokens and application keys are distinct. Previously issued owner tokens without standard `sub` and `exp` claims must be renewed.

Integration operations use `X-App-ID: <application UUID>` and `X-API-Key: <application key>`, from the application backend only:

| Operation | Route | JSON body |
| --- | --- | --- |
| Begin TOTP setup | `POST /api/integration/totp/enroll` | `external_user_id` |
| Confirm possession and activate | `POST /api/integration/totp/activate` | `external_user_id`, `code` |
| Verify TOTP | `POST /api/integration/totp/verify` | `external_user_id`, `code` |
| Delete TOTP setup | `DELETE /api/integration/totp/enrollment` | `external_user_id` |
| Send one-time challenge | `POST /api/integration/challenges` | `external_user_id`, `channel`, `destination` |
| Verify challenge | `POST /api/integration/challenges/verify` | `external_user_id`, `challenge_id`, `code` |

For example, after the owner creates an application and securely configures its ID and API key, its backend can request a delivered challenge:

```sh
curl -X POST http://127.0.0.1:8000/api/integration/challenges \
  -H 'Content-Type: application/json' \
  -H "X-App-ID: $OTP_APP_ID" -H "X-API-Key: $OTP_API_KEY" \
  -d '{"external_user_id":"customer-42","channel":"email","destination":"customer@example.com"}'
```

The backend sends the received `challenge_id`, the same `external_user_id` and the user's code to `POST /api/integration/challenges/verify` with the same headers. Keep these values on the server; do not put the integration key in frontend code.

For TOTP, enrollment returns a sensitive `provisioning_uri` once; present it as a QR code to the authorized end user, then activate with a current authenticator code. The activation code is consumed, so wait for the next 30-second step before testing verification. TOTP secrets are encrypted at rest with `OTP_ENCRYPTION_KEY`. The service does not expose an endpoint to retrieve current TOTP codes.

For delivered codes, `channel` is `email`, `sms`, or `whatsapp`; phone destinations use E.164 format. Challenges expire after five minutes, are bound to application and external user, are rate-limited and are consumed atomically on successful verification. Provider credentials must be configured for real delivery. The application backend must determine which destinations are trusted; the service does not establish ownership of email addresses or phone numbers.

TOTP verification and challenge verification reject reuse. Limits return 429. This service intentionally leaves account recovery and recovery of a lost TOTP authenticator to a separately designed identity-verification process; removing an enrollment with the application key does not itself verify the end user.

## Existing data and API compatibility

The former `/api/code/*` and `/api/otp/*` endpoints are no longer mounted because they conflated application owners and end users. Existing owner accounts remain usable, but prior application credentials and TOTP enrollments are not automatically trusted in the new model.

New application records use separate tables. To inspect the number of legacy application records eligible for copying, start the updated service so the new tables exist and run:

```sh
python -m scripts.migrate_legacy_apps
```

This is a read-only dry run. After backing up the database, `python -m scripts.migrate_legacy_apps --apply` copies eligible applications and prints newly generated API keys **once**; capture and store that output securely. It does not delete old tables or migrate legacy TOTP enrollments, because mapping old users to application-owned external IDs must be established by the application owner. Enroll those users again through the new integration API after verifying their identity. A database backup and a tested rollback plan are required before deployment.

## Development checks

```sh
ruff check .
ruff format --check .
mypy
TEST_REDIS_URL=redis://localhost:6379/15 DATABASE_URL=sqlite:// ENV=test pytest
```

`requirements-dev.txt` installs the lint, format, type-checking and test-client tools. Mypy checks the application and scripts and requires function type annotations. The Redis integration tests run only when `TEST_REDIS_URL` is set, and clean up only their own test keys. CI provisions Redis and runs them automatically. Other integration tests use SQLite, fake Redis and mocked delivery providers. Test real provider delivery and the application backend's identity checks separately in staging.

Logging uses the standard Python logging system and writes to stderr by default; importing a module does not create a log directory or file.
