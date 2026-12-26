from __future__ import annotations

import math
import os
import random
import statistics
import sys
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.devops import (
    Alert,
    AnomalyEvent,
    Deployment,
    Incident,
    InfrastructureMetric,
    PipelineRun,
    Prediction,
    RecoveryAction,
    SecurityScan,
)
from app.models.projects import Project

FEATURE_NAMES = [
    "cpu_percent",
    "memory_percent",
    "disk_percent",
    "network_kbps",
    "response_time_ms",
    "error_rate",
    "restart_count",
]


def _metric_to_vector(sample: dict[str, float | int | None]) -> list[float]:
    defaults = {
        "cpu_percent": 30.0,
        "memory_percent": 45.0,
        "disk_percent": 40.0,
        "network_kbps": 150.0,
        "response_time_ms": 150.0,
        "error_rate": 0.0,
        "restart_count": 0.0,
    }
    return [float(sample[k]) if sample.get(k) is not None else defaults[k] for k in FEATURE_NAMES]


def _baseline_rows() -> list[list[float]]:
    """Deterministic normal-operation baseline used only when project history has < 12 samples."""
    rng = random.Random(42)
    rows: list[list[float]] = []
    for _ in range(120):
        rows.append(
            [
                min(72.0, max(5.0, rng.gauss(32.0, 9.0))),
                min(75.0, max(15.0, rng.gauss(46.0, 8.0))),
                min(75.0, max(10.0, rng.gauss(42.0, 6.0))),
                min(450.0, max(20.0, rng.gauss(180.0, 55.0))),
                min(420.0, max(25.0, rng.gauss(140.0, 40.0))),
                min(2.0, max(0.0, rng.expovariate(3.0))),
                float(1 if rng.random() < 0.05 else 0),
            ]
        )
    return rows


def _can_use_sklearn() -> bool:
    mode = os.getenv("ML_BACKEND", "auto").lower()
    if mode == "pure_python":
        return False
    if mode == "sklearn":
        return True
    # Windows Smart App Control blocks/stalls unsigned numpy/scipy .pyd extensions on host;
    # Linux containers (Docker) run scikit-learn natively.
    return sys.platform != "win32"


def _score_with_sklearn(train_rows: list[list[float]], sample_vec: list[float]) -> tuple[str, float, str] | None:
    if not _can_use_sklearn():
        return None
    try:
        import numpy as np
        from sklearn.ensemble import IsolationForest

        model = IsolationForest(contamination=0.05, random_state=42, n_estimators=100)
        model.fit(np.array(train_rows, dtype=float))
        vec = np.array([sample_vec], dtype=float)
        pred = int(model.predict(vec)[0])
        score = float(model.decision_function(vec)[0])
        return ("anomalous" if pred == -1 else "normal"), round(score, 4), "scikit-learn-isolation-forest"
    except ImportError:
        return None


def _score_pure_python(train_rows: list[list[float]], sample_vec: list[float]) -> tuple[str, float, str]:
    """Pure-Python multivariate robust z-score fallback when native numpy/sklearn DLLs are blocked."""
    max_z = 0.0
    total_sq = 0.0
    for idx in range(len(sample_vec)):
        col = [row[idx] for row in train_rows]
        mean = statistics.fmean(col)
        stdev = statistics.pstdev(col) or 1.0
        z = abs(sample_vec[idx] - mean) / max(stdev, 1.0)
        max_z = max(max_z, z)
        total_sq += z * z
    rms_z = math.sqrt(total_sq / len(sample_vec))
    is_anomalous = max_z >= 3.2 or rms_z >= 2.2
    score = round(0.25 - (rms_z * 0.12), 4)
    return ("anomalous" if is_anomalous else "normal"), score, "pure-python-robust-zscore"


def _ols_pure_python(points: list[tuple[int, float]]) -> tuple[float, float]:
    n = len(points)
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    x_mean = sum(xs) / n
    y_mean = sum(ys) / n
    ss_xx = sum((x - x_mean) ** 2 for x in xs)
    if ss_xx == 0:
        return 0.0, 0.0
    ss_xy = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    slope = ss_xy / ss_xx
    intercept = y_mean - slope * x_mean
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 1.0
    return slope, max(0.0, min(1.0, r2))


def _fit_linear_trend(points: list[tuple[int, float]]) -> tuple[float, float]:
    if not _can_use_sklearn():
        return _ols_pure_python(points)
    try:
        import numpy as np
        from sklearn.linear_model import LinearRegression

        xs = np.array([[p[0]] for p in points], dtype=float)
        ys = np.array([p[1] for p in points], dtype=float)
        reg = LinearRegression().fit(xs, ys)
        return float(reg.coef_[0]), max(0.0, min(1.0, float(reg.score(xs, ys))))
    except ImportError:
        return _ols_pure_python(points)


async def run_anomaly_detection(
    db: AsyncSession,
    project: Project,
    current_sample: dict[str, Any],
    observed: InfrastructureMetric | None = None,
) -> AnomalyEvent:
    """Run IsolationForest anomaly detection over infrastructure metrics."""
    query = select(InfrastructureMetric).where(InfrastructureMetric.project_id == project.id)
    if observed is not None:
        query = query.where(InfrastructureMetric.source == observed.source,
                            InfrastructureMetric.recorded_at < observed.recorded_at)
    history_rows = (
        await db.execute(
            query
            .order_by(desc(InfrastructureMetric.recorded_at))
            .limit(200)
        )
    ).scalars().all()

    features = [key for key in FEATURE_NAMES if current_sample.get(key) is not None]
    history_rows = [r for r in history_rows if all(getattr(r, key) is not None for key in features)]
    using_baseline = len(history_rows) < 12
    train_rows = (
        _baseline_rows()
        if using_baseline
        else [
            _metric_to_vector(
                {
                    "cpu_percent": r.cpu_percent,
                    "memory_percent": r.memory_percent,
                    "disk_percent": r.disk_percent,
                    "network_kbps": r.network_kbps,
                    "response_time_ms": r.response_time_ms,
                    "error_rate": r.error_rate,
                    "restart_count": r.restart_count,
                }
            )
            for r in history_rows
        ]
    )

    sample_vec = _metric_to_vector(current_sample)
    indexes = [FEATURE_NAMES.index(k) for k in features]
    train_rows = [[row[i] for i in indexes] for row in train_rows]
    sample_vec = [sample_vec[i] for i in indexes]
    scored = _score_with_sklearn(train_rows, sample_vec) or _score_pure_python(train_rows, sample_vec)
    status, anomaly_score, engine_used = scored

    reasons: list[str] = []
    if (current_sample.get("cpu_percent") or 0) > 80:
        reasons.append(f"CPU at {current_sample['cpu_percent']}%")
    if (current_sample.get("memory_percent") or 0) > 80:
        reasons.append(f"Memory at {current_sample['memory_percent']}%")
    if (current_sample.get("error_rate") or 0) > 3:
        reasons.append(f"Error rate at {current_sample['error_rate']}%")
    if (current_sample.get("response_time_ms") or 0) > 1000:
        reasons.append(f"Latency at {current_sample['response_time_ms']} ms")
    if (current_sample.get("restart_count") or 0) >= 2:
        reasons.append(f"{current_sample['restart_count']} container restarts")

    basis = "synthetic normal baseline (<12 recorded samples)" if using_baseline else f"{len(history_rows)} project samples"
    if status == "anomalous":
        detail = "; ".join(reasons) if reasons else "Multi-metric deviation outside normal cluster"
        explanation = f"Anomalous telemetry detected via {engine_used} ({basis}): {detail}."[:500]
    else:
        explanation = f"Telemetry within expected operating envelope via {engine_used} ({basis})."[:500]

    event = AnomalyEvent(
        project_id=project.id,
        status=status,
        anomaly_score=anomaly_score,
        explanation=explanation,
        metrics_snapshot={
            **{k: current_sample.get(k) for k in FEATURE_NAMES},
            "training_basis": "baseline_fallback" if using_baseline else "project_history",
            "engine": engine_used,
            "source": observed.source if observed else "supplied values",
            "recorded_at": observed.recorded_at.isoformat() if observed else None,
        },
        detected_at=datetime.now(timezone.utc),
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def run_failure_prediction(db: AsyncSession, project: Project) -> list[Prediction]:
    """Analyze historical CPU, memory, and latency trends with linear regression."""
    rows = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id == project.id)
            .order_by(InfrastructureMetric.recorded_at.desc())
            .limit(120)
        )
    ).scalars().all()

    rows = list(reversed(rows))
    if len(rows) < 4:
        return []

    created: list[Prediction] = []
    targets = [
        ("memory_percent", 95.0, "Potential memory exhaustion risk", "Review memory leaks and increase container memory limit or replicas"),
        ("cpu_percent", 95.0, "Potential CPU saturation risk", "Enable horizontal scaling or optimize CPU-intensive handlers"),
        ("response_time_ms", 3000.0, "Potential latency degradation risk", "Inspect downstream database queries and upstream dependencies"),
    ]

    for field, danger_threshold, summary_prefix, action in targets:
        observations = [r for r in rows if getattr(r, field) is not None]
        if not observations:
            continue
        source = observations[-1].source
        points = list(enumerate(float(getattr(r, field)) for r in observations if r.source == source))
        if len(points) < 4:
            continue

        slope, r2 = _fit_linear_trend(points)
        latest = points[-1][1]

        if slope > 0.5 and latest > danger_threshold * 0.5:
            steps_to_threshold = max(1.0, (danger_threshold - latest) / slope)
            risk = "high" if steps_to_threshold <= 10 or latest >= danger_threshold * 0.85 else "medium"
            window = "Threshold reached" if latest >= danger_threshold else f"~{int(round(steps_to_threshold))} samples"
            pred = Prediction(
                project_id=project.id,
                metric_name=field,
                risk_level=risk,
                forecast_window=window,
                prediction_summary=f"{summary_prefix} · {source} (+{slope:.2f} per sample, latest {latest:.1f}).",
                contributing_metrics={"source": source, "latest": latest, "slope_per_interval": round(slope, 3), "samples": len(points)},
                recommended_action=action,
                confidence=round(r2, 2),
            )
            db.add(pred)
            created.append(pred)

    if created:
        await db.commit()
        for item in created:
            await db.refresh(item)
    return created


async def answer_devops_question(
    db: AsyncSession,
    project_ids: list[Any],
    question: str,
) -> dict[str, Any]:
    """Answer DevOps troubleshooting questions strictly from recorded IntelliDeploy database state."""
    if not project_ids:
        return {
            "answer": "No projects are registered for your account yet. Create a project and connect its repository or health URL first.",
            "evidence": {},
        }

    recent_runs = (
        await db.execute(
            select(PipelineRun)
            .where(PipelineRun.project_id.in_(project_ids))
            .order_by(desc(PipelineRun.started_at))
            .limit(5)
        )
    ).scalars().all()
    recent_deploys = (
        await db.execute(
            select(Deployment)
            .where(Deployment.project_id.in_(project_ids))
            .order_by(desc(Deployment.created_at))
            .limit(5)
        )
    ).scalars().all()
    open_alerts = (
        await db.execute(
            select(Alert)
            .where(Alert.project_id.in_(project_ids), Alert.status == "open")
            .order_by(desc(Alert.triggered_at))
            .limit(5)
        )
    ).scalars().all()
    open_incidents = (
        await db.execute(
            select(Incident)
            .where(Incident.project_id.in_(project_ids), Incident.status != "resolved")
            .order_by(desc(Incident.detected_at))
            .limit(5)
        )
    ).scalars().all()
    latest_metrics = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id.in_(project_ids))
            .order_by(desc(InfrastructureMetric.recorded_at))
            .limit(5)
        )
    ).scalars().all()
    recent_anomalies = (
        await db.execute(
            select(AnomalyEvent)
            .where(AnomalyEvent.project_id.in_(project_ids), AnomalyEvent.status == "anomalous")
            .order_by(desc(AnomalyEvent.detected_at))
            .limit(3)
        )
    ).scalars().all()
    recent_scans = (
        await db.execute(
            select(SecurityScan)
            .where(SecurityScan.project_id.in_(project_ids))
            .order_by(desc(SecurityScan.scanned_at))
            .limit(3)
        )
    ).scalars().all()
    recent_recoveries = (
        await db.execute(
            select(RecoveryAction)
            .where(RecoveryAction.project_id.in_(project_ids))
            .order_by(desc(RecoveryAction.created_at))
            .limit(3)
        )
    ).scalars().all()

    q = question.lower()
    findings: list[str] = []

    if open_alerts:
        findings.append(
            f"{len(open_alerts)} open alert(s): " + "; ".join(a.message for a in open_alerts[:3])
        )
    if open_incidents:
        findings.append(
            f"{len(open_incidents)} open incident(s): "
            + "; ".join(f"[{i.severity}] {i.title}" for i in open_incidents[:3])
        )
    if "deploy" in q or "fail" in q or "pipeline" in q:
        failed_deploys = [d for d in recent_deploys if d.status == "failed"]
        failed_runs = [r for r in recent_runs if r.status == "failed"]
        if failed_deploys:
            findings.append(
                f"Latest failed deployment is version {failed_deploys[0].version} (health: {failed_deploys[0].health_status})."
            )
        if failed_runs:
            findings.append(
                f"Latest failed pipeline run on branch '{failed_runs[0].branch}'."
            )
    if ("cpu" in q or "memory" in q or "slow" in q or "latency" in q or "health" in q) and latest_metrics:
        m = latest_metrics[0]
        def measured(value, unit):
            return f"{value}{unit}" if value is not None else "unavailable"
        findings.append(
            f"Latest recorded telemetry ({m.source}): CPU={measured(m.cpu_percent, '%')}, Memory={measured(m.memory_percent, '%')}, Latency={measured(m.response_time_ms, ' ms')}, Error rate={measured(m.error_rate, '%')}."
        )
    if recent_anomalies:
        findings.append(f"Recent ML anomaly: {recent_anomalies[0].explanation}")
    if recent_scans and not recent_scans[0].policy_passed:
        blocked = recent_scans[0]
        findings.append(
            f"Security policy gate blocked target '{blocked.target}' ({blocked.critical_count} critical, {blocked.high_count} high)."
        )
    if recent_recoveries:
        findings.append(
            f"Latest recovery action '{recent_recoveries[0].action_type}' is '{recent_recoveries[0].status}'."
        )

    if not findings:
        answer = (
            "No matching evidence found in the recent records for this question. "
            "Check the Live Monitoring or CI/CD Pipelines tabs if you need to run a fresh health probe or trigger a pipeline."
        )
    else:
        answer = "Based on recorded IntelliDeploy telemetry and operational logs:\n- " + "\n- ".join(findings)

    return {
        "answer": answer,
        "evidence": {
            "open_alerts": len(open_alerts),
            "open_incidents": len(open_incidents),
            "recent_pipeline_runs": len(recent_runs),
            "recent_deployments": len(recent_deploys),
            "recent_anomalies": len(recent_anomalies),
        },
    }
