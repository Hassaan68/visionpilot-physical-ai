"""SQLAlchemy async ORM tables for VisionPilot persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ExperimentORM(Base):
    __tablename__ = "experiments"

    experiment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    controller_type: Mapped[str] = mapped_column(String(64), nullable=False)
    device_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    objective_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    max_iterations: Mapped[int] = mapped_column(Integer, nullable=False)
    iterations_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    objective_achieved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stop_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_captures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_actions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    initial_settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    final_settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    comparisons_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    report_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    started_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CaptureORM(Base):
    __tablename__ = "captures"

    capture_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    experiment_id: Mapped[str | None] = mapped_column(
        String(128), ForeignKey("experiments.experiment_id", ondelete="SET NULL"), index=True
    )
    iteration: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    command_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    device_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mime_type: Mapped[str] = mapped_column(String(32), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    camera_settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    quality_metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    captured_at_device_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at_server_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class TraceEventORM(Base):
    __tablename__ = "trace_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("experiments.experiment_id", ondelete="CASCADE"), index=True
    )
    iteration: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
