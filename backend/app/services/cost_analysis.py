from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.devops import CostReport, InfrastructureMetric
from app.models.projects import Project


async def generate_cost_estimate(
    db: AsyncSession,
    project: Project,
    environment: str,
    allocated_vcpu: float,
    allocated_memory_gb: float,
) -> CostReport:
    """Compute an explicitly labeled monthly cost estimate from recorded utilization metrics."""
    rows = (
        await db.execute(
            select(InfrastructureMetric)
            .where(InfrastructureMetric.project_id == project.id)
            .order_by(desc(InfrastructureMetric.recorded_at))
            .limit(100)
        )
    ).scalars().all()

    cpu_vals = [r.cpu_percent for r in rows if r.cpu_percent is not None]
    mem_vals = [r.memory_percent for r in rows if r.memory_percent is not None]
    cpu_avg = round(sum(cpu_vals) / len(cpu_vals), 2) if cpu_vals else None
    mem_avg = round(sum(mem_vals) / len(mem_vals), 2) if mem_vals else None

    # Standard rough reference pricing (explicitly marked as estimate, not cloud billing)
    monthly_usd = round((allocated_vcpu * 24.0) + (allocated_memory_gb * 3.5), 2)
    recommendations: list[str] = []
    potential_savings = 0.0

    if cpu_avg is not None and mem_avg is not None:
        if cpu_avg < 20.0 and mem_avg < 30.0 and allocated_vcpu >= 2.0:
            potential_savings = round(monthly_usd * 0.4, 2)
            recommendations.append(
                f"ESTIMATE: Average CPU ({cpu_avg}%) and Memory ({mem_avg}%) indicate underutilization; consider downsizing vCPU/RAM by ~40%."
            )
        elif cpu_avg > 80.0 or mem_avg > 85.0:
            recommendations.append(
                f"ESTIMATE: High average utilization (CPU {cpu_avg}%, Memory {mem_avg}%); avoid downsizing and evaluate autoscaling."
            )
        else:
            recommendations.append("ESTIMATE: Current resource allocation aligns reasonably with recorded utilization.")
    else:
        recommendations.append(
            "ESTIMATE: No CPU/memory utilization metrics recorded yet; sizing recommendations require live infrastructure telemetry."
        )

    recommendations.insert(0, f"{allocated_vcpu:g} vCPU · {allocated_memory_gb:g} GB RAM · {len(cpu_vals)} CPU and {len(mem_vals)} memory samples")
    report = CostReport(
        project_id=project.id,
        environment=environment,
        is_estimate=True,
        estimated_monthly_usd=monthly_usd,
        potential_savings_usd=potential_savings,
        cpu_avg_percent=cpu_avg,
        memory_avg_percent=mem_avg,
        recommendations=recommendations,
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return report
