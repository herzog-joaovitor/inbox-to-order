import os

# Before anything reads the settings: tests must never touch a real database or the AI allowance.
os.environ["ITO_DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://ito:ito@localhost:5432/inbox_to_order_test"
)
os.environ["ITO_EXTRACTOR"] = "rules"
os.environ["ITO_CLOUDFLARE_API_TOKEN"] = ""

from uuid import uuid4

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
    return TestClient(create_app(), headers={"X-Visitor": str(uuid4())})


@pytest.fixture
def settings():
    return Settings(_env_file=None)
