import sys

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app.models.db import db
from app.models.tables import App, ClientApplication, User
from app.routes.app_router import key_hash
from scripts.migrate_legacy_apps import main


def test_migration_dry_run_and_idempotent_apply(monkeypatch, capsys):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        owner = User(username="owner", email="owner@example.com")
        session.add(owner)
        session.commit()
        session.refresh(owner)
        legacy = App(name="Legacy", owner_id=owner.id, api_key_secret="old-private-key")
        session.add(legacy)
        session.commit()
        session.refresh(legacy)
        legacy_id = legacy.id
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(sys, "argv", ["migrate"])
    main()
    assert "Dry run" in capsys.readouterr().out
    with Session(engine) as session:
        assert session.exec(select(ClientApplication)).all() == []
    monkeypatch.setattr(sys, "argv", ["migrate", "--apply"])
    main()
    output = capsys.readouterr().out
    assert "old-private-key" not in output
    key_line = next(line for line in output.splitlines() if line.startswith(str(legacy_id)))
    new_key = key_line.split()[1]
    with Session(engine) as session:
        migrated = session.get(ClientApplication, legacy_id)
        assert migrated.api_key_hash == key_hash(new_key)
        assert session.get(App, legacy_id).api_key_secret == "old-private-key"
    main()
    assert "0 legacy applications eligible" in capsys.readouterr().out
    engine.dispose()
