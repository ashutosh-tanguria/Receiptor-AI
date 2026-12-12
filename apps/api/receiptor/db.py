import hashlib
import secrets
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    create_engine,
    event,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sq_insert
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import Settings

DATA = JSON().with_variant(JSONB, "postgresql")
JOB_ATTEMPTS = 3
LEASE_SECONDS = 220


def uid() -> str:
    return str(uuid4())


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "receiptor_workspaces"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    currency: Mapped[str] = mapped_column(String(3))
    period_start: Mapped[str | None] = mapped_column(String(10))
    period_end: Mapped[str | None] = mapped_column(String(10))
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    deleting: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class AccountWorkspace(Base):
    __tablename__ = "receiptor_account_workspaces"
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class Document(Base):
    __tablename__ = "receiptor_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    mime: Mapped[str] = mapped_column(String(30))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    pages: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str | None] = mapped_column(String(64))
    remote: Mapped[bool] = mapped_column(Boolean, default=False)


class SourceBlob(Base):
    __tablename__ = "receiptor_source_blobs"
    document_id: Mapped[str] = mapped_column(ForeignKey(Document.id, ondelete="CASCADE"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Preview(Base):
    __tablename__ = "receiptor_previews"
    document_id: Mapped[str] = mapped_column(ForeignKey(Document.id, ondelete="CASCADE"), primary_key=True)
    page: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)


class Receipt(Base):
    __tablename__ = "receiptor_receipts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey(Document.id, ondelete="CASCADE"), unique=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    fields: Mapped[dict] = mapped_column(DATA, default=dict)
    evidence: Mapped[list] = mapped_column(DATA, default=list)
    decisions: Mapped[dict] = mapped_column(DATA, default=dict)
    result: Mapped[dict] = mapped_column(DATA, default=dict)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class Job(Base):
    __tablename__ = "receiptor_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    receipt_id: Mapped[str] = mapped_column(ForeignKey(Receipt.id, ondelete="CASCADE"), unique=True)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    lease: Mapped[int] = mapped_column(BigInteger, default=0)
    claim_token: Mapped[str | None] = mapped_column(String(36))
    progress: Mapped[str] = mapped_column(String(32), default="queued")
    error: Mapped[str | None] = mapped_column(String(60))
    created: Mapped[str] = mapped_column(String(32), default=timestamp)
    __table_args__ = (Index("receiptor_jobs_pending", "state", "lease", "created"),)


class Audit(Base):
    __tablename__ = "receiptor_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    receipt_id: Mapped[str] = mapped_column(ForeignKey(Receipt.id, ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(DATA)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class FXRow(Base):
    __tablename__ = "receiptor_fx"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    cache_key: Mapped[str] = mapped_column(String(24), unique=True)
    observation: Mapped[dict] = mapped_column(DATA)


class FXAttempt(Base):
    __tablename__ = "receiptor_fx_attempts"
    cache_key: Mapped[str] = mapped_column(String(24), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[int] = mapped_column(BigInteger, default=0)


class Counter(Base):
    __tablename__ = "receiptor_counters"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    expires: Mapped[int] = mapped_column(BigInteger, index=True)


class Usage(Base):
    __tablename__ = "receiptor_usage"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    receipt_id: Mapped[str | None] = mapped_column(ForeignKey(Receipt.id, ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(24))
    model: Mapped[str] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(32), default="reserved")
    data: Mapped[dict] = mapped_column(DATA, default=dict)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class Business(Base):
    __tablename__ = "receiptor_businesses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    currency: Mapped[str] = mapped_column(String(3))
    policy: Mapped[dict] = mapped_column(DATA, default=dict)


class BusinessMember(Base):
    __tablename__ = "receiptor_business_members"
    business_id: Mapped[str] = mapped_column(ForeignKey(Business.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(12))


class BusinessClaim(Base):
    __tablename__ = "receiptor_business_claims"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    business_id: Mapped[str] = mapped_column(ForeignKey(Business.id, ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    receipt_id: Mapped[str] = mapped_column(ForeignKey(Receipt.id, ondelete="CASCADE"))
    claimant: Mapped[str] = mapped_column(String(36))
    purpose: Mapped[str] = mapped_column(String(400))
    state: Mapped[str] = mapped_column(String(20), default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(DATA, default=dict)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)
    __table_args__ = (UniqueConstraint("business_id", "receipt_id"),)


class BusinessEvent(Base):
    __tablename__ = "receiptor_business_events"
    claim_id: Mapped[str] = mapped_column(ForeignKey(BusinessClaim.id, ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(400))
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class PaymentImport(Base):
    __tablename__ = "receiptor_payment_imports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(160))
    sha256: Mapped[str] = mapped_column(String(64))
    rows: Mapped[list] = mapped_column(DATA)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)
    __table_args__ = (Index("receiptor_payment_import_hash", "workspace_id", "sha256", unique=True),)


class PaymentDecision(Base):
    __tablename__ = "receiptor_payment_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))
    payment_key: Mapped[str] = mapped_column(String(255))
    data: Mapped[dict] = mapped_column(DATA)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)
    __table_args__ = (Index("receiptor_payment_decision_rev", "workspace_id", "revision", unique=True),)


class PaymentImportSource(Base):
    __tablename__ = "receiptor_payment_import_sources"
    import_id: Mapped[str] = mapped_column(ForeignKey(PaymentImport.id, ondelete="CASCADE"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class ExpenseGroup(Base):
    __tablename__ = "receiptor_expense_groups"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    currency: Mapped[str] = mapped_column(String(3))
    participants: Mapped[list] = mapped_column(DATA)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class GroupMember(Base):
    __tablename__ = "receiptor_group_members"
    group_id: Mapped[str] = mapped_column(ForeignKey(ExpenseGroup.id, ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    participant_id: Mapped[str] = mapped_column(String(36))
    __table_args__ = (UniqueConstraint("group_id", "participant_id"),)


class GroupInvite(Base):
    __tablename__ = "receiptor_group_invites"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    group_id: Mapped[str] = mapped_column(ForeignKey(ExpenseGroup.id, ondelete="CASCADE"), index=True)
    participant_id: Mapped[str] = mapped_column(String(36))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[int] = mapped_column(BigInteger)
    consumed_by: Mapped[str | None] = mapped_column(String(36))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class GroupAllocation(Base):
    __tablename__ = "receiptor_group_allocations"
    receipt_id: Mapped[str] = mapped_column(ForeignKey(Receipt.id, ondelete="CASCADE"), primary_key=True)
    group_id: Mapped[str] = mapped_column(ForeignKey(ExpenseGroup.id, ondelete="CASCADE"), index=True)
    data: Mapped[dict] = mapped_column(DATA)


class GroupEvent(Base):
    __tablename__ = "receiptor_group_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    group_id: Mapped[str] = mapped_column(ForeignKey(ExpenseGroup.id, ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(24))
    data: Mapped[dict] = mapped_column(DATA)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)
    __table_args__ = (
        Index("receiptor_group_event_revision", "group_id", "revision", unique=True),
        Index("receiptor_group_event_request", "group_id", "request_key", unique=True),
    )


class TelegramPairing(Base):
    __tablename__ = "receiptor_telegram_pairings"
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), index=True)
    expires: Mapped[int] = mapped_column(BigInteger, index=True)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False)


class TelegramBinding(Base):
    __tablename__ = "receiptor_telegram_bindings"
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), unique=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    created: Mapped[str] = mapped_column(String(32), default=timestamp)


class TelegramUpdate(Base):
    __tablename__ = "receiptor_telegram_updates"
    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    expires: Mapped[int] = mapped_column(BigInteger, index=True)


class TelegramPreference(Base):
    __tablename__ = "receiptor_telegram_preferences"
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(DATA)
    next_summary: Mapped[int | None] = mapped_column(BigInteger, index=True)


class TelegramNotification(Base):
    __tablename__ = "receiptor_telegram_notifications"
    workspace_id: Mapped[str] = mapped_column(ForeignKey(Workspace.id, ondelete="CASCADE"), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    binding_created: Mapped[str] = mapped_column(String(32))
    channel: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(DATA)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[int] = mapped_column(BigInteger)
    expires: Mapped[int] = mapped_column(BigInteger, index=True)
    claim: Mapped[str | None] = mapped_column(String(36))
    delivered_at: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (Index("receiptor_telegram_due", "state", "due_at"),)


class Database:
    def __init__(self, settings: Settings):
        try:
            dsn = settings.database_url.removeprefix("postgres://")
            url = make_url("postgresql://" + dsn if dsn != settings.database_url else dsn)
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL must be a complete SQLite or PostgreSQL connection URI") from None
        if url.get_backend_name() == "postgresql" and not (url.host or url.query.get("host")):
            raise ValueError("DATABASE_URL must include a PostgreSQL host or Unix socket")
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        self.sqlite = url.get_backend_name() == "sqlite"
        if self.sqlite and url.database and url.database != ":memory:":
            Path(url.database).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
        if self.sqlite:
            event.listen(self.engine, "connect", self._sqlite_config)

    @staticmethod
    def _sqlite_config(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=6000")
        cursor.close()

    def migrate(self):
        from .migrate import apply

        apply(self.engine)

    @contextmanager
    def session(self, *, write: bool = False):
        with Session(self.engine, expire_on_commit=False) as session, session.begin():
            if self.sqlite:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield session

    def insert(self, table):
        return sq_insert(table) if self.sqlite else pg_insert(table)

    def reserve(self, session: Session, key: str, limit: int, expires: int) -> bool:
        if limit <= 0:
            return False
        return (
            session.execute(
                self.insert(Counter)
                .values(key=key, count=1, expires=expires)
                .on_conflict_do_update(
                    index_elements=[Counter.key],
                    set_={"count": Counter.count + 1},
                    where=Counter.count < limit,
                )
                .returning(Counter.key)
            ).scalar_one_or_none()
            is not None
        )

    def claim(self, on_change=None) -> tuple[str, str] | None:
        now = int(time.time())
        with self.session(write=True) as session:
            expired = session.scalars(
                update(Job)
                .where(Job.state == "processing", Job.lease <= now, Job.attempt >= JOB_ATTEMPTS)
                .values(state="failed", error="lease_expired", claim_token=None)
                .returning(Job)
            ).all()
            if on_change:
                for job in expired:
                    on_change(session, job)
            query = (
                select(Job)
                .join(Workspace)
                .where(
                    ~Workspace.deleting,
                    Job.attempt < JOB_ATTEMPTS,
                    (Job.state == "queued") | ((Job.state == "processing") & (Job.lease <= now)),
                )
                .order_by(Job.created, Job.id)
                .limit(1)
            )
            job = session.scalar(query.with_for_update(skip_locked=True, of=Job))
            if job is None:
                return None
            job.state = "processing"
            job.progress = "prepare"
            job.attempt += 1
            job.claim_token = uid()
            job.lease = now + LEASE_SECONDS
            if on_change:
                on_change(session, job)
            return job.id, job.claim_token

    @staticmethod
    def active_job(session: Session, job_id: str, token: str) -> Job | None:
        return session.scalar(
            select(Job)
            .where(
                Job.id == job_id,
                Job.claim_token == token,
                Job.state == "processing",
                Job.lease > int(time.time()),
            )
            .with_for_update()
        )


def new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, digest(token)
