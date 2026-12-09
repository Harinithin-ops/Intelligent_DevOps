from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.devops import SecurityScan, Vulnerability
from app.models.projects import Project


async def record_security_scan(
    db: AsyncSession,
    project: Project,
    scanner: str,
    target: str,
    trivy_report: dict | None = None,
) -> SecurityScan:
    """Ingest a Trivy JSON report or evaluate baseline policy checks without fabricating fake CVEs."""
    findings: list[dict] = []
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}

    if trivy_report:
        for result in trivy_report.get("Results") or []:
            for vuln in result.get("Vulnerabilities") or []:
                sev = str(vuln.get("Severity") or "LOW").upper()
                if sev not in counts:
                    sev = "LOW"
                counts[sev] += 1
                findings.append(
                    {
                        "package_name": str(vuln.get("PkgName") or "unknown")[:120],
                        "installed_version": str(vuln.get("InstalledVersion") or "unknown")[:60],
                        "fixed_version": str(vuln.get("FixedVersion"))[:60] if vuln.get("FixedVersion") else None,
                        "cve_id": str(vuln.get("VulnerabilityID"))[:40] if vuln.get("VulnerabilityID") else None,
                        "severity": sev.lower(),
                        "title": str(vuln.get("Title") or vuln.get("Description") or "Vulnerability")[:300],
                    }
                )
        summary = f"Parsed Trivy report for '{target}': {counts['CRITICAL']} critical, {counts['HIGH']} high."
    else:
        # Configuration hygiene check when no external Trivy JSON payload is supplied
        if project.health_url and project.health_url.startswith("http://"):
            counts["MEDIUM"] += 1
            findings.append(
                {
                    "package_name": "transport-security",
                    "installed_version": "http",
                    "fixed_version": "https",
                    "cve_id": "CONFIG-TLS-001",
                    "severity": "medium",
                    "title": "Project health_url uses unencrypted HTTP instead of HTTPS",
                }
            )
        summary = (
            f"Configuration hygiene scan on '{target}' completed (supply Trivy JSON output in CI for container CVE scanning)."
        )

    policy_passed = counts["CRITICAL"] == 0
    scan = SecurityScan(
        project_id=project.id,
        scanner=scanner,
        target=target,
        status="completed",
        policy_passed=policy_passed,
        critical_count=counts["CRITICAL"],
        high_count=counts["HIGH"],
        medium_count=counts["MEDIUM"],
        low_count=counts["LOW"],
        summary=summary[:500],
    )
    db.add(scan)
    await db.flush()

    for f in findings:
        db.add(Vulnerability(scan_id=scan.id, **f))

    await db.commit()
    await db.refresh(scan)
    return scan
