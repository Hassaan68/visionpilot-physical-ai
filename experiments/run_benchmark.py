"""Reproducible VisionPilot benchmarking runner.

Compares:
  1. standard_capture (no closed-loop intervention)
  2. deterministic_controller (rule-based CV closed-loop control)
  3. langgraph_agent (LangGraph StateGraph using configured LLM or offline mock LLM)

Outputs JSON, CSV, Markdown report, and matplotlib summary charts under experiments/results/.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from visionpilot_backend.config import Settings  # noqa: E402
from visionpilot_backend.cv.analyzer import ImageQualityAnalyzer  # noqa: E402
from visionpilot_backend.devices.events import EventBus  # noqa: E402
from visionpilot_backend.devices.security import AuthorizationPolicy  # noqa: E402
from visionpilot_backend.devices.service import DeviceService  # noqa: E402
from visionpilot_backend.domain.models import (  # noqa: E402
    ControllerType,
    ExperimentConfig,
    ExperimentDetail,
)
from visionpilot_backend.domain.objectives import get_objective_preset  # noqa: E402
from visionpilot_backend.persistence.database import VisionPilotDatabase  # noqa: E402
from visionpilot_backend.services.experiments import (  # noqa: E402
    ExperimentService,
    SimulatorFleetManager,
)
from visionpilot_backend.simulator.scenarios import SimulationScenarioName  # noqa: E402

CONTROLLERS: tuple[ControllerType, ...] = (
    ControllerType.STANDARD_CAPTURE,
    ControllerType.DETERMINISTIC_CONTROLLER,
    ControllerType.LANGGRAPH_AGENT,
)


def _extract_row(scenario_id: str, detail: ExperimentDetail) -> dict[str, Any]:
    first_metrics = [c.quality_metrics for c in detail.captures if c.iteration == 1 and c.quality_metrics]
    last_iter = max((c.iteration for c in detail.captures), default=0)
    last_metrics = [
        c.quality_metrics for c in detail.captures if c.iteration == last_iter and c.quality_metrics
    ]

    init_sharp = sum(m.sharpness_laplacian_var for m in first_metrics) / len(first_metrics) if first_metrics else 0.0
    final_sharp = sum(m.sharpness_laplacian_var for m in last_metrics) / len(last_metrics) if last_metrics else 0.0
    init_bright = sum(m.brightness_mean for m in first_metrics) / len(first_metrics) if first_metrics else 0.0
    final_bright = sum(m.brightness_mean for m in last_metrics) / len(last_metrics) if last_metrics else 0.0
    init_de = detail.comparisons[0].max_delta_e_ciede2000 if detail.comparisons else None
    final_de = detail.comparisons[-1].max_delta_e_ciede2000 if detail.comparisons else None

    return {
        "scenario_id": scenario_id,
        "execution_mode": detail.execution_mode.value,
        "is_simulated": detail.is_simulated,
        "controller_type": detail.controller_type.value,
        "objective_achieved": detail.objective_achieved,
        "stop_reason": detail.stop_reason.value if detail.stop_reason else None,
        "iterations_completed": detail.iterations_completed,
        "total_captures": detail.total_captures,
        "total_actions": detail.total_actions,
        "tool_failures": detail.tool_failures,
        "duration_ms": round(detail.total_duration_ms, 2),
        "prompt_tokens": detail.total_prompt_tokens,
        "completion_tokens": detail.total_completion_tokens,
        "estimated_cost_usd": detail.estimated_cost_usd,
        "initial_sharpness": round(init_sharp, 2),
        "final_sharpness": round(final_sharp, 2),
        "initial_brightness": round(init_bright, 2),
        "final_brightness": round(final_bright, 2),
        "initial_cross_device_delta_e": init_de,
        "final_cross_device_delta_e": final_de,
    }


def _generate_charts(rows: list[dict[str, Any]], output_dir: Path) -> Path:
    controllers = [c.value for c in CONTROLLERS]
    success_rates = []
    avg_captures = []
    avg_durations = []

    for ctrl in controllers:
        ctrl_rows = [r for r in rows if r["controller_type"] == ctrl]
        if not ctrl_rows:
            success_rates.append(0.0)
            avg_captures.append(0.0)
            avg_durations.append(0.0)
            continue
        success_rates.append(100.0 * sum(1 for r in ctrl_rows if r["objective_achieved"]) / len(ctrl_rows))
        avg_captures.append(sum(r["total_captures"] for r in ctrl_rows) / len(ctrl_rows))
        avg_durations.append(sum(r["duration_ms"] for r in ctrl_rows) / len(ctrl_rows))

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2))
    labels = ["Standard\nCapture", "Deterministic\nController", "LangGraph\nAgent"]
    colors = ["#64748b", "#0ea5e9", "#10b981"]

    axes[0].bar(labels, success_rates, color=colors)
    axes[0].set_ylim(0, 110)
    axes[0].set_ylabel("Objective Success Rate (%)")
    axes[0].set_title("Success Rate (Simulated)")

    axes[1].bar(labels, avg_captures, color=colors)
    axes[1].set_ylabel("Mean Captures / Run")
    axes[1].set_title("Acquisition Count")

    axes[2].bar(labels, avg_durations, color=colors)
    axes[2].set_ylabel("Mean Time to Completion (ms)")
    axes[2].set_title("End-to-End Latency")

    fig.suptitle("VisionPilot Simulated Benchmark Comparison (Not Physical Hardware)", fontsize=11)
    fig.tight_layout()
    chart_path = output_dir / "benchmark_sim_summary.png"
    fig.savefig(chart_path, dpi=140)
    plt.close(fig)
    return chart_path


async def run_simulated_benchmark(
    scenarios_path: Path,
    output_dir: Path,
    llm_mode: str = "mock",
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    spec = json.loads(scenarios_path.read_text(encoding="utf-8"))

    bench_data_dir = output_dir / "_runtime_data"
    bench_data_dir.mkdir(parents=True, exist_ok=True)
    db_file = bench_data_dir / "benchmark_sim.db"
    if db_file.exists():
        db_file.unlink()

    settings = Settings(
        data_dir=bench_data_dir,
        database_url=f"sqlite+aiosqlite:///{db_file.resolve()}",
        llm_mode="litellm" if llm_mode == "litellm" else "mock",
        log_level="WARNING",
    )
    db = VisionPilotDatabase(settings)
    await db.initialize()
    auth = AuthorizationPolicy(settings)
    event_bus = EventBus()
    analyzer = ImageQualityAnalyzer()
    devices = DeviceService(settings, db, auth, event_bus)
    simulators = SimulatorFleetManager(settings, devices)
    experiments = ExperimentService(
        settings=settings,
        device_service=devices,
        analyzer=analyzer,
        db=db,
        event_bus=event_bus,
    )

    rows: list[dict[str, Any]] = []
    try:
        for scenario_def in spec["scenarios"]:
            for ctrl in CONTROLLERS:
                dev_ids: list[str] = []
                for dev in scenario_def["devices"]:
                    dev_id = f"{dev['device_id']}-{ctrl.value}"
                    await simulators.spawn(
                        scenario=SimulationScenarioName(dev["scenario"]),
                        device_id=dev_id,
                        device_name=f"Sim {dev['scenario']}",
                        send_previews=False,
                    )
                    dev_ids.append(dev_id)

                cfg = ExperimentConfig(
                    name=f"{scenario_def['name']} [{ctrl.value}]",
                    device_ids=dev_ids,
                    controller_type=ctrl,
                    objective=get_objective_preset(scenario_def["objective_preset"]),
                    max_iterations=scenario_def["max_iterations"],
                )
                detail = await experiments.start_experiment(cfg, wait=True)
                assert isinstance(detail, ExperimentDetail)
                rows.append(_extract_row(scenario_def["id"], detail))
                await simulators.stop_all()
    finally:
        await simulators.stop_all()
        await db.close()

    # Aggregate summary by controller
    aggregates: dict[str, dict[str, Any]] = {}
    for ctrl in CONTROLLERS:
        ctrl_rows = [r for r in rows if r["controller_type"] == ctrl.value]
        n = max(1, len(ctrl_rows))
        aggregates[ctrl.value] = {
            "runs": len(ctrl_rows),
            "success_count": sum(1 for r in ctrl_rows if r["objective_achieved"]),
            "success_rate_pct": round(100.0 * sum(1 for r in ctrl_rows if r["objective_achieved"]) / n, 1),
            "mean_captures": round(sum(r["total_captures"] for r in ctrl_rows) / n, 2),
            "mean_actions": round(sum(r["total_actions"] for r in ctrl_rows) / n, 2),
            "total_tool_failures": sum(r["tool_failures"] for r in ctrl_rows),
            "mean_duration_ms": round(sum(r["duration_ms"] for r in ctrl_rows) / n, 2),
            "total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in ctrl_rows),
            "total_estimated_cost_usd": round(sum(r["estimated_cost_usd"] for r in ctrl_rows), 6),
        }

    generated_at = datetime.now(UTC).isoformat()
    payload = {
        "benchmark_suite": spec["benchmark_suite"],
        "execution_mode": "simulation",
        "is_simulated": True,
        "llm_mode": llm_mode,
        "generated_at_utc": generated_at,
        "disclaimer": spec["disclaimer"],
        "aggregates": aggregates,
        "runs": rows,
    }

    json_path = output_dir / "benchmark_sim_results.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    csv_path = output_dir / "benchmark_sim_results.csv"
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    chart_path = _generate_charts(rows, output_dir)

    md_lines = [
        "# VisionPilot Simulated Benchmark Report",
        "",
        f"> **Execution Mode**: SIMULATION ONLY (`llm_mode={llm_mode}`)",
        f"> **Generated**: `{generated_at}`",
        f"> **Note**: {spec['disclaimer']}",
        "",
        "## Controller Aggregates",
        "",
        "| Controller | Success Rate | Mean Captures | Mean Actions | Tool Failures | Mean Duration (ms) | Total Tokens | Est. Cost (USD) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for ctrl_name, agg in aggregates.items():
        md_lines.append(
            f"| `{ctrl_name}` | {agg['success_rate_pct']}% ({agg['success_count']}/{agg['runs']}) | "
            f"{agg['mean_captures']} | {agg['mean_actions']} | {agg['total_tool_failures']} | "
            f"{agg['mean_duration_ms']} | {agg['total_tokens']} | ${agg['total_estimated_cost_usd']:.6f} |"
        )

    md_lines.extend(
        [
            "",
            "## Per-Scenario Runs",
            "",
            "| Scenario | Controller | Achieved | Stop Reason | Init->Final Sharpness | Init->Final Brightness | Init->Final ΔE00 | Captures | Actions | Duration (ms) |",
            "| :--- | :--- | :---: | :--- | :--- | :--- | :--- | ---: | ---: | ---: |",
        ]
    )
    for r in rows:
        de_str = (
            f"{r['initial_cross_device_delta_e']} -> {r['final_cross_device_delta_e']}"
            if r["initial_cross_device_delta_e"] is not None
            else "n/a"
        )
        md_lines.append(
            f"| `{r['scenario_id']}` | `{r['controller_type']}` | "
            f"{'PASS' if r['objective_achieved'] else 'FAIL'} | `{r['stop_reason']}` | "
            f"{r['initial_sharpness']} -> {r['final_sharpness']} | "
            f"{r['initial_brightness']} -> {r['final_brightness']} | {de_str} | "
            f"{r['total_captures']} | {r['total_actions']} | {r['duration_ms']} |"
        )
    md_lines.extend(["", f"![Simulated Benchmark Summary]({chart_path.name})", ""])

    md_path = output_dir / "benchmark_sim_report.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VisionPilot simulated benchmark suite.")
    parser.add_argument(
        "--scenarios",
        type=Path,
        default=Path(__file__).resolve().parent / "scenarios.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "results",
    )
    parser.add_argument("--llm-mode", choices=["mock", "litellm"], default="mock")
    args = parser.parse_args()

    result = asyncio.run(
        run_simulated_benchmark(args.scenarios, args.output_dir, llm_mode=args.llm_mode)
    )
    print(json.dumps(result["aggregates"], indent=2))


if __name__ == "__main__":
    main()
