from collections.abc import Generator, Iterator
from contextlib import contextmanager

from sqlmodel import Session, SQLModel, create_engine

from app.models import tables as _tables  # noqa: F401  # Register all models in metadata.
from app.utils.logger import Logger
from config import settings


class DB:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = create_engine(database_url)

    def create_db_and_tables(self) -> None:
        SQLModel.metadata.create_all(self.engine)

    def init_db(self) -> None:
        Logger.info("Creating tables on the database.")
        self.create_db_and_tables()
        Logger.info("Tables created successfully or already exist.")

    @contextmanager
    def session(self) -> Iterator[Session]:
        with Session(self.engine) as session:
            yield session


db = DB(settings.DATABASE_URL)


def get_session() -> Generator[Session, None, None]:
    with db.session() as session:
        yield session
