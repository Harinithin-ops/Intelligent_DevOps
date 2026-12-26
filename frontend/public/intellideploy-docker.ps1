# IntelliDeploy read-only Docker inventory collector. Review before running.
# Use -Preview for a local check with no network upload, or -Once for a single upload.
[CmdletBinding()]
param(
    [switch]$Preview,
    [switch]$Once,
    [ValidateSet("https://intellideploy.vercel.app", "http://localhost:8000", "http://127.0.0.1:8000")]
    [string]$Server = "http://localhost:8000"
)
$ErrorActionPreference = "Stop"

function Get-IntelliDeployInventory {
    $version = docker version --format "{{.Server.Version}}"
    if ($LASTEXITCODE -ne 0 -or !$version) { throw "Start Docker Desktop and verify your Docker context." }
    $containers = @(docker container ls --all --no-trunc --format "{{.ID}}|{{.Names}}|{{.Image}}|{{.State}}")
    if ($LASTEXITCODE -ne 0) { throw "Could not read containers. No snapshot was sent." }
    $images = @(docker image ls --no-trunc --format "{{.ID}}|{{.Repository}}:{{.Tag}}|{{.Size}}")
    if ($LASTEXITCODE -ne 0) { throw "Could not read images. No snapshot was sent." }
    $records = @(
        foreach ($line in $containers) {
            $id, $name, $image, $state = $line.Split('|')
            @{kind = "container"; id = $id; name = $name; image = $image; state = $state}
        }
        foreach ($line in $images) {
            $id, $name, $size = $line.Split('|')
            @{kind = "image"; id = ($id -replace "^sha256:", ""); name = $name; size = $size}
        }
    )
    return @{version = $version; records = $records}
}

$snapshot = Get-IntelliDeployInventory
if ($Preview) {
    $snapshot | ConvertTo-Json -Depth 4
    return
}
Write-Output "Destination: $Server. Uploading Docker version, container IDs, names, images, states, tags and sizes."
$secureKey = Read-Host "Paste the temporary collector key from IntelliDeploy" -AsSecureString
$credential = [System.Net.NetworkCredential]::new("", $secureKey)
try {
    do {
        $headers = @{Authorization = "Bearer " + $credential.Password}
        $result = Invoke-RestMethod -Method Post -Uri "$Server/api/docker/engine/snapshot" -Headers $headers -ContentType "application/json" -Body ($snapshot | ConvertTo-Json -Depth 4 -Compress) -MaximumRedirection 0 -TimeoutSec 30
        Write-Output "$(Get-Date -Format s) - Sent $($result.accepted) records."
        if ($Once) { break }
        Start-Sleep -Seconds 60
        $snapshot = Get-IntelliDeployInventory
    } while ($true)
} finally {
    $headers = $null
    $credential = $null
    $secureKey.Dispose()
}
