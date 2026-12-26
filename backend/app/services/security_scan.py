from __future__ import annotations

from fastapi import HTTPException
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

    if trivy_report is not None or scanner == "trivy":
        results = (trivy_report or {}).get("Results")
        if not isinstance(results, list) or not results:
            raise HTTPException(422, "Provide a Trivy JSON report with at least one result.")
        scanner = "trivy"
        for result in results:
            if not isinstance(result, dict) or not ("Target" in result or "Vulnerabilities" in result):
                raise HTTPException(422, "Invalid Trivy target.")
            vulnerabilities = result.get("Vulnerabilities", [])
            if not isinstance(vulnerabilities, list):
                raise HTTPException(422, "Invalid Trivy vulnerabilities list.")
            for vuln in vulnerabilities:
                if not isinstance(vuln, dict) or not vuln.get("VulnerabilityID"):
                    raise HTTPException(422, "Invalid Trivy vulnerability.")
                sev = str(vuln.get("Severity") or "UNKNOWN").upper()
                if sev not in counts:
                    sev = "UNKNOWN"
                counts[sev] = counts.get(sev, 0) + 1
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
        summary = f"Imported {len(findings)} findings across {len(results)} targets, including {counts.get('UNKNOWN', 0)} with unknown severity."
    else:
        # Configuration hygiene check when no external Trivy JSON payload is supplied
        scanner = "config-hygiene"
        if not project.health_url:
            raise HTTPException(422, "Set a health URL before checking transport security.")
        if project.health_url.startswith("http://"):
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
        summary = "Checked only the configured health URL scheme. No container scan was performed."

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
