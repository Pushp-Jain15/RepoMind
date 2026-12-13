import os
from pathlib import Path

from dotenv import load_dotenv

from sqlalchemy import JSON
from sqlalchemy.dialects.sqlite import insert

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey
)

from sqlalchemy.orm import (
    declarative_base,
    sessionmaker,
    relationship
)

from datetime import datetime, timezone


# ==================================================
# DATABASE CONFIGURATION
# ==================================================

load_dotenv(Path(__file__).resolve().parent / ".env")

DATABASE_URL = os.getenv("REPOMIND_DATABASE_URL", "sqlite:///./repomind.db")


# Create database engine
engine = create_engine(
    DATABASE_URL,
    connect_args={
        "check_same_thread": False
    }
)


# Create base class
Base = declarative_base()


# ==================================================
# REPOSITORY TABLE
# ==================================================

class Repository(Base):

    __tablename__ = "repositories"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    owner = Column(
        String,
        nullable=False
    )

    name = Column(
        String,
        nullable=False
    )

    url = Column(
        String,
        unique=True,
        nullable=False
    )

    # One repository can have many analyses
    analyses = relationship(
        "Analysis",
        back_populates="repository"
    )


# ==================================================
# ANALYSIS TABLE
# ==================================================

class Analysis(Base):

    __tablename__ = "analyses"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    repository_id = Column(
        Integer,
        ForeignKey("repositories.id"),
        nullable=False
    )

    stars = Column(Integer)

    forks = Column(Integer)

    open_issues = Column(Integer)

    analyzed_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    # Connect analysis to repository
    repository = relationship(
        "Repository",
        back_populates="analyses"
    )


class Snapshot(Base):
    __tablename__ = "analysis_snapshots"

    analysis_id = Column(Integer, ForeignKey("analyses.id"), primary_key=True)
    payload = Column(JSON, nullable=False)


# ==================================================
# CREATE DATABASE TABLES
# ==================================================

Base.metadata.create_all(
    bind=engine
)


# ==================================================
# DATABASE SESSION
# ==================================================

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,

    # IMPORTANT:
    # Keep object values available after commit.
    expire_on_commit=False
)


def save_analysis(payload):
    repo = payload["repository"]
    url = f'https://github.com/{repo["full_name"].lower()}'
    with SessionLocal.begin() as db:
        db.execute(insert(Repository).values(
            url=url, owner=repo["owner"], name=repo["name"],
        ).on_conflict_do_nothing(index_elements=["url"]))
        repository = db.query(Repository).filter_by(url=url).one()
        analysis = Analysis(
            repository_id=repository.id, stars=repo["stars"], forks=repo["forks"],
            open_issues=payload["issues"]["actual_open_issues"],
        )
        db.add(analysis)
        db.flush()
        payload["analysis_id"] = analysis.id
        payload["analyzed_at"] = analysis.analyzed_at.isoformat() + "Z"
        db.add(Snapshot(analysis_id=analysis.id, payload=payload))
    return payload
