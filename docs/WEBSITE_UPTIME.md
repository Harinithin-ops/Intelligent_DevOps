# Website uptime

Set `UPTIME_SCHEDULER_SECRET` to a random secret of at least 32 characters in the API environment. Set the same value in the GitHub Actions secret of that name and set `UPTIME_API_URL` to the HTTPS origin serving the API. Configure `HEALTH_PROBE_ALLOWED_URLS` with the comma-separated approved project URLs in production. The scheduled workflow calls the protected endpoint every five minutes after it is enabled on the default branch.

GitHub scheduled runs can be delayed or dropped during high load. The dashboard refreshes every 20 seconds while visible and marks data stale after 15 minutes. Two consecutive failed checks open one alert. A successful check resolves it. At the nominal interval, an outage is detected on the second failed check, usually 5–10 minutes after it begins.

Each check resolves the destination, rejects non-public addresses and connects to the validated address. Each redirect is checked again. HTTPS uses certificate verification and records the certificate expiry. Check history is retained for 30 days and pruned during checks. Uptime is the percentage of successful recorded checks in the selected period.

The workflow requires an accessible API and configured secrets. For local testing, call the scheduled endpoint with the same bearer secret. Local/private URLs are rejected by the website monitor.
