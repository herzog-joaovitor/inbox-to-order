import os

# Before anything reads the settings: tests must never touch a real database or a paid API.
os.environ["ITO_DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://ito:ito@localhost:5432/inbox_to_order_test"
)
os.environ["ITO_EXTRACTOR"] = "rules"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from inbox_to_order.api import create_app
from inbox_to_order.config import Settings
from inbox_to_order.db import Base, get_engine


@pytest.fixture
def db():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def client(db):
    return TestClient(create_app())


@pytest.fixture
def settings():
    return Settings(_env_file=None)
