import asyncio
import socket
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from app.core import database
from app.core.config import get_settings
from app.models.devops import WebsiteCheck
from app.services import website_monitor
from tests.conftest import register_and_get_csrf


@pytest.mark.asyncio
async def test_scheduled_outage_recovery_and_history(test_client, monkeypatch):
    headers = {"X-CSRF-Token": await register_and_get_csrf(test_client, "uptime@example.com")}
    project = (await test_client.post("/api/projects", headers=headers,
        json={"name": "Controlled", "health_url": "https://status.example.com/health"})).json()
    secret = "test-scheduler-secret-" + "x" * 32
    monkeypatch.setattr(get_settings(), "uptime_scheduler_secret", secret)
    calls = []
    status = 503

    async def respond(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        calls.append(status)
        writer.write(f"HTTP/1.1 {status} Test\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    connect = asyncio.open_connection
    async def connect_fixture(address, remote_port, **kwargs):
        assert address == "8.8.8.8" and remote_port == 80
        return await connect("127.0.0.1", port, **kwargs)
    async def resolve(host, port):
        assert host == "status.example.com"
        return "8.8.8.8"
    request = await test_client.patch("/api/projects/" + project["id"], headers=headers,
                                      json={"health_url": "http://status.example.com/health"})
    assert request.is_success
    monkeypatch.setattr(website_monitor, "public_address", resolve)
    monkeypatch.setattr(asyncio, "open_connection", connect_fixture)
    scheduler = {"Authorization": "Bearer " + secret}
    async def scheduled():
        async with database.SessionLocal() as db:
            await db.execute(update(WebsiteCheck).values(checked_at=datetime.now(timezone.utc) - timedelta(minutes=5)))
            await db.commit()
        result = await test_client.post("/api/monitoring/scheduled", headers=scheduler)
        assert result.json() == {"checked": 1, "skipped": 0}
    assert (await test_client.post("/api/monitoring/scheduled")).status_code == 401
    async with server:
        await scheduled()
        assert not (await test_client.get("/api/monitoring/alerts")).json()
        await scheduled()
        await scheduled()
        alerts = (await test_client.get("/api/monitoring/alerts")).json()
        assert len(alerts) == 1 and alerts[0]["status"] == "open"
        status = 200
        await scheduled()
    alerts = (await test_client.get("/api/monitoring/alerts")).json()
    assert len(alerts) == 1 and alerts[0]["status"] == "resolved"
    history = (await test_client.get("/api/monitoring/history/" + project["id"] + "?days=7")).json()
    assert history["uptime_percent"] == 25 and len(history["checks"]) == 4
    assert history["checks"][-1]["http_status"] == 200
    result = await test_client.post("/api/monitoring/scheduled", headers={"Authorization": "Bearer " + secret})
    assert result.json() == {"checked": 0, "skipped": 1}
    assert len(calls) == 4


@pytest.mark.asyncio
async def test_dns_rejects_private_and_mixed_addresses(monkeypatch):
    async def resolve(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
                for ip in ("8.8.8.8", "127.0.0.1")]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    with pytest.raises(ValueError):
        await website_monitor.public_address("example.com", 443)


@pytest.mark.asyncio
async def test_redirect_revalidates_destination(monkeypatch):
    hosts = []

    async def resolve(host, port):
        hosts.append(host)
        if host == "127.0.0.1":
            raise ValueError("Private address")
        return "8.8.8.8"

    class Reader:
        async def readuntil(self, separator):
            return b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/\r\n\r\n"

    class Writer:
        def write(self, data): pass
        async def drain(self): pass
        def close(self): pass
        async def wait_closed(self): pass

    async def connect(address, *args, **kwargs):
        assert address == "8.8.8.8"
        return Reader(), Writer()

    monkeypatch.setattr(website_monitor, "public_address", resolve)
    monkeypatch.setattr(website_monitor.asyncio, "open_connection", connect)
    with pytest.raises(ValueError):
        await website_monitor.fetch_public("http://example.com/")
    assert hosts == ["example.com", "127.0.0.1"]
