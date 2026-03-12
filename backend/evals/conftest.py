"""
DeepEval eval harness: in-memory DB and FastAPI TestClient so evals run without a live server.
"""
import os
import sys
from pathlib import Path

# Give DeepEval more time for LLM-as-judge metrics (avoids TimeoutError on slower runs)
os.environ.setdefault("DEEPEVAL_PER_TASK_TIMEOUT_SECONDS_OVERRIDE", "300")
os.environ.setdefault("DEEPEVAL_PER_ATTEMPT_TIMEOUT_SECONDS_OVERRIDE", "120")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

import database

# Shared in-memory SQLite so all threads see the same DB
database.SQLALCHEMY_DATABASE_URI = "sqlite:///file:memdb1?mode=memory&cache=shared"
database.engine = create_engine(
    database.SQLALCHEMY_DATABASE_URI,
    connect_args={"check_same_thread": False},
)
database.SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=database.engine
)
database.init_db()

from fastapi.testclient import TestClient
import main

# Use in-memory agent session DB for evals so we don't touch conversations.db (avoids "database disk image is malformed")
main.AGENT_SESSION_DB = ":memory:"

app = main.app


@pytest.fixture
def client():
    """FastAPI TestClient for the app."""
    with TestClient(app) as c:
        c.get("/health")
        yield c
