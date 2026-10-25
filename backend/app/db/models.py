from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Work(Base):
    __tablename__ = "works"
    __table_args__ = (CheckConstraint("bangumi_subject_id > 0"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    bangumi_subject_id: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(Text)
    name_cn: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    air_date: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[float | None] = mapped_column(Float)
    rank: Mapped[int | None]
    metadata_checked_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))


class CollectionSnapshot(Base):
    __tablename__ = "collection_snapshots"
    __table_args__ = (
        CheckConstraint(
            "(present = 0 AND status IS NULL) OR "
            "(present = 1 AND status IS NOT NULL AND status IN "
            "('wish','watching','completed','on_hold','dropped'))"
        ),
        CheckConstraint("revision >= 0 AND missing_runs >= 0"),
    )

    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), primary_key=True)
    present: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str | None] = mapped_column(String(16))
    revision: Mapped[int] = mapped_column(Integer)
    missing_runs: Mapped[int] = mapped_column(Integer)
    confirmed_at: Mapped[str | None] = mapped_column(String(40))
    first_collected_locally_at: Mapped[str | None] = mapped_column(String(40))


class ResourceNote(Base):
    __tablename__ = "resource_notes"
    __table_args__ = (
        CheckConstraint("source_url IS NULL OR length(source_url) <= 4096"),
        CheckConstraint("length(note) <= 2000"),
    )

    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), primary_key=True)
    source_url: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)
    source_title: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    updated_at: Mapped[str] = mapped_column(String(40))
