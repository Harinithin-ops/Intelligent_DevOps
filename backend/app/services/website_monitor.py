"""Public website checks with DNS pinning and bounded redirects."""
import asyncio
import ipaddress
import socket
import ssl
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.models.devops import Alert, InfrastructureMetric, WebsiteCheck
from app.models.projects import Project

RETENTION_DAYS = 30


async def public_address(host, port):
    addresses = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    ips = list(dict.fromkeys(item[4][0] for item in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast
                      or ipaddress.ip_address(ip).is_reserved for ip in ips):
        raise ValueError("Destination is not a public address")
    return ips[0]


async def fetch_public(url):
    for _ in range(5):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                or parsed.port not in (None, 80 if parsed.scheme == "http" else 443)):
            raise ValueError("Invalid public URL")
        host = parsed.hostname.encode("idna").decode("ascii")
        port = 443 if parsed.scheme == "https" else 80
        address = await public_address(host, port)
        context = ssl.create_default_context() if parsed.scheme == "https" else None
        reader, writer = await asyncio.open_connection(
            address, port, ssl=context, server_hostname=host if context else None, limit=65536
        )
        try:
            expiry = None
            if context:
                cert = writer.get_extra_info("ssl_object").getpeercert()
                expiry = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
            path = httpx.URL(url).raw_path.decode("ascii")
            authority = "[" + host + "]" if ":" in host else host
            writer.write(f"GET {path} HTTP/1.1\r\nHost: {authority}\r\nConnection: close\r\nUser-Agent: IntelliDeploy-Uptime/1\r\n\r\n".encode("ascii"))
            await writer.drain()
            headers = await reader.readuntil(b"\r\n\r\n")
            lines = headers.decode("iso-8859-1").split("\r\n")
            status = int(lines[0].split()[1])
            location = next((line.split(":", 1)[1].strip() for line in lines[1:]
                             if line.lower().startswith("location:")), None)
        finally:
            writer.close()
            await writer.wait_closed()
        if status in (301, 302, 303, 307, 308) and location:
            url = urljoin(url, location)
            continue
        return status, expiry
    raise ValueError("Too many redirects")


async def check_website(db, project_id, scheduled=False):
    # Serialize checks and alert transitions for each project across workers.
    project = await db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if not project or not project.health_url:
        raise ValueError("Project has no website URL")
    cfg = get_settings()
    if cfg.app_env == "production" and project.health_url not in {
        url.strip() for url in cfg.health_probe_allowed_urls.split(",") if url.strip()
    }:
        raise ValueError("Website URL is not approved for production checks")
    previous = await db.scalar(select(WebsiteCheck).where(
        WebsiteCheck.project_id == project.id, WebsiteCheck.target_url == project.health_url
    ).order_by(WebsiteCheck.checked_at.desc()).limit(1))
    if scheduled and previous:
        checked = previous.checked_at
        if not checked.tzinfo:
            checked = checked.replace(tzinfo=timezone.utc)
        if checked > datetime.now(timezone.utc) - timedelta(minutes=4):
            await db.commit()
            return None
    start = time.perf_counter()
    status = expiry = error = None
    try:
        status, expiry = await asyncio.wait_for(fetch_public(project.health_url), timeout=12)
    except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
        error = type(exc).__name__
    now = datetime.now(timezone.utc)
    healthy = status is not None and 200 <= status < 300
    row = WebsiteCheck(project_id=project.id, target_url=project.health_url, checked_at=now,
                       http_status=status, response_time_ms=round((time.perf_counter() - start) * 1000, 2),
                       tls_expires_at=expiry, healthy=healthy, error=error)
    db.add(row)
    db.add(InfrastructureMetric(project_id=project.id, source="http_probe", http_status=status,
                                response_time_ms=row.response_time_ms, error_rate=0 if healthy else 100,
                                recorded_at=now))
    alert = await db.scalar(select(Alert).where(
        Alert.project_id == project.id, Alert.metric_name == "website_uptime", Alert.status == "open"
    ).limit(1))
    if healthy and alert:
        alert.status, alert.resolved_at = "resolved", now
    elif not healthy and previous and not previous.healthy and not alert:
        db.add(Alert(project_id=project.id, metric_name="website_uptime", threshold=2,
                     observed_value=2, severity="critical", status="open",
                     message=f"Website {project.name} failed two consecutive checks."))
    await db.execute(delete(WebsiteCheck).where(
        WebsiteCheck.checked_at < now - timedelta(days=RETENTION_DAYS)
    ).execution_options(synchronize_session=False))
    await db.commit()
    return row
