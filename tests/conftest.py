from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.db import Base, get_db
from app.main import app, get_triage_service
from app.mcp_server import set_session_factory
from app.triage.service import FakeLLMProvider, TriageService


@pytest.fixture()
def db_session_factory() -> Generator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    set_session_factory(factory)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_session_factory: sessionmaker[Session]) -> Generator[Session]:
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session_factory: sessionmaker[Session]) -> Generator[TestClient]:
    def _override_get_db() -> Generator[Session]:
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    def _override_triage_service() -> TriageService:
        settings = Settings(
            database_url="sqlite://",
            llm_provider="fake",
            llm_base_url="",
            llm_api_key="",
            llm_model="fake-triage-v1",
            llm_timeout_seconds=5.0,
            confidence_threshold=0.60,
            log_level="INFO",
        )
        return TriageService(settings=settings, provider=FakeLLMProvider())

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_triage_service] = _override_triage_service
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
