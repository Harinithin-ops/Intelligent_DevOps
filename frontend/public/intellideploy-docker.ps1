# IntelliDeploy read-only Docker inventory collector. Review before running.
# Use -Preview for a local check with no network upload, or -Once for a single upload.
[CmdletBinding()]
param(
    [switch]$Preview,
    [switch]$Once,
    [switch]$ManualKey,
    [switch]$Reconnect,
    [ValidateSet("https://intellideploy.vercel.app", "http://localhost:8000", "http://127.0.0.1:8000")]
    [string]$Server = "http://localhost:8000"
)
$ErrorActionPreference = "Stop"

function ConvertTo-ByteCount([string]$Value) {
    if ($Value.Trim() -match '^([0-9.]+)\s*(B|KiB|MiB|GiB|TiB|kB|MB|GB|TB)$') {
        $amount = [double]::Parse($Matches[1], [Globalization.CultureInfo]::InvariantCulture)
        $units = @{ B = 1; KiB = 1024; MiB = 1048576; GiB = 1073741824; TiB = 1099511627776; kB = 1000; MB = 1000000; GB = 1000000000; TB = 1000000000000 }
        return [long]($amount * $units[$Matches[2]])
    }
    return $null
}

function Get-IntelliDeployInventory {
    $version = docker version --format "{{.Server.Version}}"
    if ($LASTEXITCODE -ne 0 -or !$version) { throw "Start Docker Desktop and verify your Docker context." }
    $containers = @(docker container ls --all --no-trunc --format "{{.ID}}")
    if ($LASTEXITCODE -ne 0) { throw "Could not read containers. No snapshot was sent." }
    $images = @(docker image ls --no-trunc --digests --format "{{.ID}}|{{.Repository}}:{{.Tag}}|{{.Size}}|{{.Digest}}")
    if ($LASTEXITCODE -ne 0) { throw "Could not read images. No snapshot was sent." }
    $stats = @{}
    if ($containers.Count) {
        $samples = @(docker stats --all --no-stream --no-trunc --format "{{json .}}")
        if ($LASTEXITCODE -ne 0) { throw "Could not read container resource usage." }
        foreach ($sample in $samples) {
            $row = $sample | ConvertFrom-Json
            $stats[$row.ID] = $row
        }
    }
    $records = @(
        foreach ($id in $containers) {
            $raw = docker container inspect --format '{{json .}}' $id
            if ($LASTEXITCODE -ne 0) { throw "Could not inspect a container. Retrying inventory." }
            $container = $raw | ConvertFrom-Json
            $health = if ($container.State.Health) { $container.State.Health.Status } else { "none" }
            $record = @{kind = "container"; id = $id; name = $container.Name.TrimStart('/'); image = $container.Config.Image; state = $container.State.Status; health = $health; restarts = $container.RestartCount}
            $sample = $stats[$id]
            if ($sample -and $sample.CPUPerc -match '^([0-9.]+)%$') {
                $record.cpu_percent = [double]::Parse($Matches[1], [Globalization.CultureInfo]::InvariantCulture)
                $used, $limit = $sample.MemUsage.Split('/')
                $record.memory_bytes = ConvertTo-ByteCount $used
                $record.memory_limit_bytes = ConvertTo-ByteCount $limit
            }
            $record
        }
        foreach ($line in $images) {
            $id, $name, $size, $digest = $line.Split('|')
            $record = @{kind = "image"; id = ($id -replace "^sha256:", ""); name = $name; size = $size}
            if ($digest -match '^sha256:[a-f0-9]{64}$') { $record.digest = $digest }
            $record
        }
    )
    return @{version = $version; records = $records}
}

if ($Preview) {
    Get-IntelliDeployInventory | ConvertTo-Json -Depth 5
    return
}
Write-Output "Destination: $Server. Uploading Docker version, container IDs, names, images, states, tags and sizes."
$localData = Join-Path $env:LOCALAPPDATA "IntelliDeploy"
$profileName = ($Server -replace "[^a-zA-Z0-9]", "_") + ".collector"
$keyFile = Join-Path $localData $profileName

function Connect-Collector {
    $device = Invoke-RestMethod -Method Post -Uri "$Server/api/docker/engine/device/start" -MaximumRedirection 0 -TimeoutSec 15
    $site = if ($Server.StartsWith("https://")) { $Server } else { "http://localhost:3000" }
    $approvalUrl = "$site/settings?tab=connections&device=docker"
    Write-Host "Open $approvalUrl and approve the code shown here: $($device.code)"
    try { Start-Process $approvalUrl } catch { Write-Host "Open the address above in your browser." }
    $deadline = [DateTimeOffset]::UtcNow.AddSeconds(600)
    $pollBody = @{device_token = $device.device_token} | ConvertTo-Json -Compress
    while ([DateTimeOffset]::UtcNow -lt $deadline) {
        Start-Sleep -Seconds 5
        try {
            $answer = Invoke-RestMethod -Method Post -Uri "$Server/api/docker/engine/device/poll" -Body $pollBody -ContentType "application/json" -MaximumRedirection 0 -TimeoutSec 15
        } catch {
            $status = $_.Exception.Response.StatusCode
            if ($status -eq 404 -or $status -eq 403) { throw "Approval expired or was rejected. Run the collector again." }
            if (!$status -or $status -eq 429 -or [int]$status -ge 500) { continue }
            throw
        }
        if ($answer.status -eq "approved" -and $answer.token -cmatch "^[A-Za-z0-9_-]{43}$") {
            return ConvertTo-SecureString -AsPlainText -Force -String $answer.token
        }
    }
    throw "Approval expired. Run the collector again to get a new code."
}

# On Windows, ConvertFrom-SecureString without a key uses the current user's DPAPI.
if ($ManualKey) {
    $secureKey = Read-Host "Paste the temporary collector key from IntelliDeploy" -AsSecureString
} elseif (!$Reconnect -and (Test-Path -LiteralPath $keyFile)) {
    try { $secureKey = Get-Content -LiteralPath $keyFile -Raw | ConvertTo-SecureString }
    catch { throw "The stored key is unavailable. Run the collector with -Reconnect." }
} else {
    $secureKey = Connect-Collector
    New-Item -ItemType Directory -Path $localData -Force | Out-Null
    $secureKey | ConvertFrom-SecureString | Set-Content -LiteralPath $keyFile -NoNewline
}
$credential = [System.Net.NetworkCredential]::new("", $secureKey)
try {
    $failures = 0
    do {
        try {
            $snapshot = Get-IntelliDeployInventory
            $headers = @{Authorization = "Bearer " + $credential.Password}
            $result = Invoke-RestMethod -Method Post -Uri "$Server/api/docker/engine/snapshot" -Headers $headers -ContentType "application/json" -Body ($snapshot | ConvertTo-Json -Depth 5 -Compress) -MaximumRedirection 0 -TimeoutSec 30
            Write-Output "$(Get-Date -Format s) - Sent $($result.accepted) records."
            $failures = 0
            if ($Once) { break }
            Start-Sleep -Seconds 60
        } catch {
            $status = $_.Exception.Response.StatusCode
            if ($status -eq 401 -or $status -eq 403) {
                throw "Collector key expired or was revoked. Run the collector with -Reconnect to approve again."
            }
            if ($Once) { throw }
            $failures++
            $delay = [Math]::Min(120, 5 * [Math]::Pow(2, [Math]::Min($failures - 1, 5)))
            Write-Warning "$(Get-Date -Format s) - Docker or upload unavailable. Retrying in $delay seconds."
            Start-Sleep -Seconds ([int]$delay)
        }
    } while ($true)
} finally {
    $headers = $null
    $credential = $null
    $secureKey.Dispose()
}
