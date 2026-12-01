"""Copy legacy applications to the integration model; dry-run by default.

Usage: python -m scripts.migrate_legacy_apps [--apply]
Back up the database and safeguard stdout before applying. Legacy OTP enrollments
are not migrated: their user identities must be mapped by the application owner.
"""

import argparse
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.models.db import db
from app.models.tables import App, ClientApplication
from app.routes.app_router import key_hash, new_key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="create new app records and print their new keys once"
    )
    args = parser.parse_args()
    # The dry run never changes the schema. Existing installations must start
    # the updated app first (or create the new tables as part of deployment).
    with Session(db.engine) as session:
        old_apps = session.exec(select(App)).all()
        existing = set(session.exec(select(ClientApplication.id)).all())
        pending = [app for app in old_apps if app.id not in existing]
        print(
            f"{len(pending)} legacy applications eligible; legacy OTP enrollments are not copied."
        )
        if not args.apply:
            print("Dry run only. Back up the database, then pass --apply to copy applications.")
            return
        keys = []
        for old in pending:
            key = new_key()
            session.add(
                ClientApplication(
                    id=old.id,
                    owner_id=old.owner_id,
                    name=old.name,
                    api_key_hash=key_hash(key),
                    created_at=old.created_at or datetime.now(timezone.utc),
                )
            )
            keys.append((old.id, key))
        session.commit()
        for app_id, key in keys:
            print(f"{app_id} {key}")
        print("Save these new keys securely; they cannot be retrieved again.")


if __name__ == "__main__":
    main()
