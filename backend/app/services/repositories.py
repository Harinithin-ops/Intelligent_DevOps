from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from sqlalchemy import text


async def lock_repository(db, full_name: str):
    # Serialize ownership checks even for the first attachment of this name.
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": full_name.lower()})

REPO_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9_./-]{1,100}$")


def normalize_github_repository(full_name: str, html_url: str, default_branch: str = "main") -> tuple[str, str, str]:
    """Validate and normalize a GitHub owner/repo identifier and URL."""
    cleaned_name = full_name.strip().strip("/")
    if cleaned_name.endswith(".git"):
        cleaned_name = cleaned_name[:-4]

    if not REPO_NAME_PATTERN.match(cleaned_name):
        raise ValueError("Repository full_name must use the 'owner/repository' format")

    parsed = urlparse(html_url.strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("Repository URL must use HTTPS (https://github.com/owner/repository)")

    host = (parsed.hostname or "").lower()
    if host not in {"github.com", "www.github.com"}:
        raise ValueError("Repository URL must point to github.com")

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) != 2:
        raise ValueError("Repository URL must be in the form https://github.com/owner/repository")

    url_repo = path_parts[1][:-4] if path_parts[1].endswith(".git") else path_parts[1]
    url_full_name = f"{path_parts[0]}/{url_repo}"

    if url_full_name.lower() != cleaned_name.lower():
        raise ValueError("Repository URL path must match repository full_name")

    normalized_full_name = cleaned_name.lower()
    normalized_url = f"https://github.com/{normalized_full_name}"

    cleaned_branch = default_branch.strip() or "main"
    if not BRANCH_PATTERN.match(cleaned_branch):
        raise ValueError("Invalid default branch name")

    return normalized_full_name, normalized_url, cleaned_branch


def validate_health_url(health_url: str | None, *, allow_private_in_dev: bool = True) -> str | None:
    if health_url is None:
        return None
    cleaned = health_url.strip()
    if not cleaned:
        return None

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Health URL must be a valid http:// or https:// URL")

    host = parsed.hostname.lower()
    if host in {"metadata.google.internal", "169.254.169.254"}:
        raise ValueError("Metadata endpoints are not allowed as health check targets")

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast:
            raise ValueError("Link-local and multicast addresses are not allowed")
        if not allow_private_in_dev and (ip.is_private or ip.is_loopback):
            raise ValueError("Private network health targets are blocked in production")
    except ValueError as exc:
        if "not allowed" in str(exc) or "blocked" in str(exc):
            raise
        # Hostname rather than literal IP; block obvious metadata hostnames
        if host.endswith(".internal") and not allow_private_in_dev:
            raise ValueError("Internal hostnames are blocked in production")

    return cleaned
