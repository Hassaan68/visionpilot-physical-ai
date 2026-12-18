"""Database repository and safe bounded file storage for VisionPilot."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from visionpilot_protocol import CameraSettings

from visionpilot_backend.config import Settings
from visionpilot_backend.domain.models import (
    CaptureRecord,
    ControllerType,
    CrossDeviceComparison,
    ExecutionMode,
    ExperimentDetail,
    ExperimentStatus,
    ExperimentSummary,
    ImageQualityMetrics,
    QualityObjective,
    StopReason,
    TraceEvent,
)
from visionpilot_backend.persistence.models import Base, CaptureORM, ExperimentORM, TraceEventORM


class ImageStore:
    """Path-traversal-safe, bounded image persistence."""

    def __init__(self, images_dir: Path, max_image_bytes: int, retention_days: int) -> None:
        self._images_dir = images_dir.resolve()
        self._images_dir.mkdir(parents=True, exist_ok=True)
        self._max_image_bytes = max_image_bytes
        self._retention_days = retention_days

    def save_image(self, capture_id: str, mime_type: str, raw_bytes: bytes) -> Path:
        if len(raw_bytes) > self._max_image_bytes:
            raise ValueError(
                f"Image byte size {len(raw_bytes)} exceeds limit {self._max_image_bytes}"
            )
        ext = ".jpg" if mime_type == "image/jpeg" else ".png"
        safe_stem = "".join(c for c in capture_id if c.isalnum() or c in ("-", "_"))
        if not safe_stem:
            safe_stem = str(uuid4())
        target = (self._images_dir / f"{safe_stem}{ext}").resolve()
        if target.parent != self._images_dir:
            raise ValueError("Resolved path escapes configured image directory")
        target.write_bytes(raw_bytes)
        return target

    def resolve_safe_path(self, file_path: str) -> Path:
        resolved = Path(file_path).resolve()
        if resolved.parent != self._images_dir:
            raise PermissionError("Access outside managed image directory is forbidden")
        if not resolved.exists():
            raise FileNotFoundError(f"Image file not found: {resolved.name}")
        return resolved

    def cleanup_expired(self) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=self._retention_days)
        removed = 0
        for item in self._images_dir.iterdir():
            if not item.is_file():
                continue
            mtime = datetime.fromtimestamp(item.stat().st_mtime, tz=UTC)
            if mtime < cutoff:
                item.unlink(missing_ok=True)
                removed += 1
        return removed


class VisionPilotDatabase:
    def __init__(self, settings: Settings) -> None:
        settings.ensure_dirs()
        self._settings = settings
        self.engine: AsyncEngine = create_async_engine(settings.database_url, echo=False)
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )
        self.image_store = ImageStore(
            images_dir=settings.images_dir(),
            max_image_bytes=settings.max_image_bytes,
            retention_days=settings.retention_days,
        )

    async def initialize(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    async def save_capture(self, capture: CaptureRecord) -> None:
        async with self.session_factory() as session:
            existing = await session.get(CaptureORM, capture.capture_id)
            if existing is None:
                row = CaptureORM(
                    capture_id=capture.capture_id,
                    experiment_id=capture.experiment_id,
                    iteration=capture.iteration,
                    command_id=capture.command_id,
                    device_id=capture.device_id,
                    is_simulated=capture.is_simulated,
                    mime_type=capture.mime_type,
                    width=capture.width,
                    height=capture.height,
                    file_path=capture.file_path,
                    sha256=capture.sha256,
                    size_bytes=capture.size_bytes,
                    camera_settings_json=capture.camera_settings.model_dump(mode="json"),
                    quality_metrics_json=(
                        capture.quality_metrics.model_dump(mode="json")
                        if capture.quality_metrics
                        else None
                    ),
                    captured_at_device_utc=capture.captured_at_device_utc,
                    received_at_server_utc=capture.received_at_server_utc,
                )
                session.add(row)
            else:
                existing.experiment_id = capture.experiment_id
                existing.iteration = capture.iteration
                existing.quality_metrics_json = (
                    capture.quality_metrics.model_dump(mode="json")
                    if capture.quality_metrics
                    else None
                )
            await session.commit()

    async def get_capture(self, capture_id: str) -> CaptureRecord | None:
        async with self.session_factory() as session:
            row = await session.get(CaptureORM, capture_id)
            return self._capture_from_orm(row) if row else None

    async def list_captures(
        self,
        *,
        device_id: str | None = None,
        experiment_id: str | None = None,
        limit: int = 50,
    ) -> list[CaptureRecord]:
        async with self.session_factory() as session:
            stmt = select(CaptureORM).order_by(desc(CaptureORM.received_at_server_utc)).limit(limit)
            if device_id:
                stmt = stmt.where(CaptureORM.device_id == device_id)
            if experiment_id:
                stmt = stmt.where(CaptureORM.experiment_id == experiment_id)
            rows = (await session.execute(stmt)).scalars().all()
            return [self._capture_from_orm(r) for r in rows]

    async def upsert_experiment(
        self,
        summary: ExperimentSummary,
        *,
        comparisons: list[CrossDeviceComparison] | None = None,
        report_markdown: str | None = None,
    ) -> None:
        async with self.session_factory() as session:
            row = await session.get(ExperimentORM, summary.experiment_id)
            init_settings = {
                dev: s.model_dump(mode="json")
                for dev, s in summary.initial_settings_by_device.items()
            }
            final_settings = {
                dev: s.model_dump(mode="json")
                for dev, s in summary.final_settings_by_device.items()
            }
            if row is None:
                row = ExperimentORM(
                    experiment_id=summary.experiment_id,
                    name=summary.name,
                    status=summary.status.value,
                    execution_mode=summary.execution_mode.value,
                    is_simulated=summary.is_simulated,
                    controller_type=summary.controller_type.value,
                    device_ids_json=list(summary.device_ids),
                    objective_json=summary.objective.model_dump(mode="json"),
                    max_iterations=summary.max_iterations,
                    iterations_completed=summary.iterations_completed,
                    objective_achieved=summary.objective_achieved,
                    stop_reason=summary.stop_reason.value if summary.stop_reason else None,
                    total_captures=summary.total_captures,
                    total_actions=summary.total_actions,
                    tool_failures=summary.tool_failures,
                    total_prompt_tokens=summary.total_prompt_tokens,
                    total_completion_tokens=summary.total_completion_tokens,
                    estimated_cost_usd=summary.estimated_cost_usd,
                    total_duration_ms=summary.total_duration_ms,
                    initial_settings_json=init_settings,
                    final_settings_json=final_settings,
                    comparisons_json=[c.model_dump(mode="json") for c in (comparisons or [])],
                    report_markdown=report_markdown,
                    error_message=summary.error_message,
                    created_at_utc=summary.created_at_utc,
                    started_at_utc=summary.started_at_utc,
                    completed_at_utc=summary.completed_at_utc,
                )
                session.add(row)
            else:
                row.status = summary.status.value
                row.execution_mode = summary.execution_mode.value
                row.is_simulated = summary.is_simulated
                row.iterations_completed = summary.iterations_completed
                row.objective_achieved = summary.objective_achieved
                row.stop_reason = summary.stop_reason.value if summary.stop_reason else None
                row.total_captures = summary.total_captures
                row.total_actions = summary.total_actions
                row.tool_failures = summary.tool_failures
                row.total_prompt_tokens = summary.total_prompt_tokens
                row.total_completion_tokens = summary.total_completion_tokens
                row.estimated_cost_usd = summary.estimated_cost_usd
                row.total_duration_ms = summary.total_duration_ms
                row.initial_settings_json = init_settings
                row.final_settings_json = final_settings
                if comparisons is not None:
                    row.comparisons_json = [c.model_dump(mode="json") for c in comparisons]
                if report_markdown is not None:
                    row.report_markdown = report_markdown
                row.error_message = summary.error_message
                row.started_at_utc = summary.started_at_utc
                row.completed_at_utc = summary.completed_at_utc
            await session.commit()

    async def append_trace_event(self, event: TraceEvent) -> None:
        async with self.session_factory() as session:
            session.add(
                TraceEventORM(
                    event_id=event.event_id,
                    experiment_id=event.experiment_id,
                    iteration=event.iteration,
                    event_type=event.event_type,
                    tool_name=event.tool_name,
                    device_id=event.device_id,
                    summary=event.summary,
                    details_json=event.details,
                    latency_ms=event.latency_ms,
                    timestamp_utc=event.timestamp_utc,
                )
            )
            await session.commit()

    async def list_experiments(self, limit: int = 50) -> list[ExperimentSummary]:
        async with self.session_factory() as session:
            stmt = select(ExperimentORM).order_by(desc(ExperimentORM.created_at_utc)).limit(limit)
            rows = (await session.execute(stmt)).scalars().all()
            return [self._summary_from_orm(r) for r in rows]

    async def get_experiment_detail(self, experiment_id: str) -> ExperimentDetail | None:
        async with self.session_factory() as session:
            row = await session.get(ExperimentORM, experiment_id)
            if row is None:
                return None
            summary = self._summary_from_orm(row)

            cap_stmt = (
                select(CaptureORM)
                .where(CaptureORM.experiment_id == experiment_id)
                .order_by(CaptureORM.received_at_server_utc)
            )
            cap_rows = (await session.execute(cap_stmt)).scalars().all()
            captures = [self._capture_from_orm(c) for c in cap_rows]

            trace_stmt = (
                select(TraceEventORM)
                .where(TraceEventORM.experiment_id == experiment_id)
                .order_by(TraceEventORM.timestamp_utc)
            )
            trace_rows = (await session.execute(trace_stmt)).scalars().all()
            traces = [
                TraceEvent(
                    event_id=t.event_id,
                    experiment_id=t.experiment_id,
                    iteration=t.iteration,
                    event_type=t.event_type,
                    tool_name=t.tool_name,
                    device_id=t.device_id,
                    summary=t.summary,
                    details=t.details_json,
                    latency_ms=t.latency_ms,
                    timestamp_utc=t.timestamp_utc,
                )
                for t in trace_rows
            ]

            comparisons = [
                CrossDeviceComparison.model_validate(item) for item in (row.comparisons_json or [])
            ]
            return ExperimentDetail(
                **summary.model_dump(),
                captures=captures,
                comparisons=comparisons,
                trace_events=traces,
                report_markdown=row.report_markdown,
            )

    @staticmethod
    def _capture_from_orm(row: CaptureORM) -> CaptureRecord:
        return CaptureRecord(
            capture_id=row.capture_id,
            experiment_id=row.experiment_id,
            iteration=row.iteration,
            command_id=row.command_id,
            device_id=row.device_id,
            is_simulated=row.is_simulated,
            mime_type=row.mime_type,
            width=row.width,
            height=row.height,
            file_path=row.file_path,
            image_url=f"/api/v1/captures/{row.capture_id}/image",
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            camera_settings=CameraSettings.model_validate(row.camera_settings_json),
            captured_at_device_utc=row.captured_at_device_utc,
            received_at_server_utc=row.received_at_server_utc,
            quality_metrics=(
                ImageQualityMetrics.model_validate(row.quality_metrics_json)
                if row.quality_metrics_json
                else None
            ),
        )

    @staticmethod
    def _summary_from_orm(row: ExperimentORM) -> ExperimentSummary:
        return ExperimentSummary(
            experiment_id=row.experiment_id,
            name=row.name,
            status=ExperimentStatus(row.status),
            execution_mode=ExecutionMode(row.execution_mode),
            is_simulated=row.is_simulated,
            controller_type=ControllerType(row.controller_type),
            device_ids=list(row.device_ids_json),
            objective=QualityObjective.model_validate(row.objective_json),
            max_iterations=row.max_iterations,
            iterations_completed=row.iterations_completed,
            objective_achieved=row.objective_achieved,
            stop_reason=StopReason(row.stop_reason) if row.stop_reason else None,
            total_captures=row.total_captures,
            total_actions=row.total_actions,
            tool_failures=row.tool_failures,
            total_prompt_tokens=row.total_prompt_tokens,
            total_completion_tokens=row.total_completion_tokens,
            estimated_cost_usd=row.estimated_cost_usd,
            total_duration_ms=row.total_duration_ms,
            initial_settings_by_device={
                k: CameraSettings.model_validate(v)
                for k, v in (row.initial_settings_json or {}).items()
            },
            final_settings_by_device={
                k: CameraSettings.model_validate(v)
                for k, v in (row.final_settings_json or {}).items()
            },
            created_at_utc=row.created_at_utc,
            started_at_utc=row.started_at_utc,
            completed_at_utc=row.completed_at_utc,
            error_message=row.error_message,
        )
