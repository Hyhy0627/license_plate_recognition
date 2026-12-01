# Runs an isolated production Compose stack with disposable credentials and data.

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$project = 'alpr-smoke-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$certDir = Join-Path $repoRoot "deploy/.smoke-$project"
$certPath = Join-Path $certDir 'fullchain.pem'
$keyPath = Join-Path $certDir 'privkey.pem'
$composeArgs = @('compose', '-p', $project, '-f', (Join-Path $repoRoot 'deploy/docker-compose.prod.yml'))
$started = $false

function New-FreePort {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    return $port
}

function Assert-DockerExit([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed with exit code $LASTEXITCODE." }
}

try {
    New-Item -ItemType Directory -Path $certDir -Force | Out-Null
    & openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' -keyout $keyPath -out $certPath 2>$null
    Assert-DockerExit 'Certificate generation'

    $httpPort = New-FreePort
    $httpsPort = New-FreePort
    while ($httpsPort -eq $httpPort) { $httpsPort = New-FreePort }
    $pgPassword = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24)).ToLowerInvariant()
    $minioPassword = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24)).ToLowerInvariant()
    $env:PUBLIC_ORIGIN = "https://localhost:$httpsPort"
    $env:ALPR_HTTP_PORT = "$httpPort"
    $env:ALPR_HTTPS_PORT = "$httpsPort"
    $env:ALPR_TLS_CERT_PATH = $certPath
    $env:ALPR_TLS_KEY_PATH = $keyPath
    $env:ALPR_DATABASE_URL = "postgresql://alpr:$pgPassword@db:5432/alpr"
    $env:POSTGRES_PASSWORD = $pgPassword
    $env:MINIO_ROOT_USER = 'alprsmoke'
    $env:MINIO_ROOT_PASSWORD = $minioPassword

    Push-Location $repoRoot
    try {
        & docker @composeArgs config --quiet
        Assert-DockerExit 'Compose validation'
        Write-Output "Starting isolated stack $project on HTTPS port $httpsPort"
        $started = $true
        & docker @composeArgs up --build --wait --wait-timeout 600 -d
        Assert-DockerExit 'Compose startup'

        $base = "https://localhost:$httpsPort"
        $web = Invoke-WebRequest -Uri $base -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($web.StatusCode -ne 200) { throw "Frontend returned $($web.StatusCode)." }
        Write-Output 'PASS frontend through Nginx'

        $health = Invoke-RestMethod -Uri "$base/api/health" -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($health.status -ne 'healthy') { throw 'Backend dependency health is not healthy.' }
        Write-Output 'PASS backend, worker, PostgreSQL, Redis and MinIO health'

        $session = [Microsoft.PowerShell.Commands.WebRequestSession]::new()
        $testPassword = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(16))
        $registration = @{ name = 'Stack smoke'; email = "$project@example.test"; password = $testPassword } | ConvertTo-Json -Compress
        $headers = @{ Origin = $env:PUBLIC_ORIGIN }
        $account = Invoke-RestMethod -Uri "$base/api/auth/register" -Method Post -Body $registration -ContentType 'application/json' -Headers $headers -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($account.user.email -ne "$project@example.test") { throw 'Registration response mismatch.' }
        $me = Invoke-RestMethod -Uri "$base/api/auth/me" -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($me.user.email -ne $account.user.email) { throw 'Redis session was not retained.' }
        Write-Output 'PASS registration and Redis-backed session'

        $image = Get-Item (Join-Path $repoRoot 'data/benchmarks/video_samples/preview.jpg')
        $detection = Invoke-RestMethod -Uri "$base/api/license-plates/detect" -Method Post -Form @{ file = $image } -Headers $headers -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 180
        if ($null -eq $detection.results) { throw 'Image recognition response has no results field.' }
        $history = Invoke-RestMethod -Uri "$base/api/license-plates/history" -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($null -eq $history.total) { throw 'History response has no total field.' }
        Write-Output 'PASS image recognition through the private worker and S3 history'

        $video = Get-Item (Join-Path $repoRoot 'data/benchmarks/video_samples/bien_so_ro_59V1_84625.webm')
        $job = Invoke-RestMethod -Uri "$base/api/video-tracking/jobs?mode=fast" -Method Post -Form @{ file = $video } -Headers $headers -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 60
        if (-not $job.id) { throw 'Video upload did not return a job ID.' }
        $deadline = (Get-Date).AddMinutes(5)
        do {
            Start-Sleep -Seconds 3
            $job = Invoke-RestMethod -Uri "$base/api/video-tracking/jobs/$($job.id)" -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        } while ($job.status -in @('queued', 'running') -and (Get-Date) -lt $deadline)
        if ($job.status -ne 'completed') { throw "Video job ended with status $($job.status): $($job.error)" }
        $jobs = Invoke-RestMethod -Uri "$base/api/video-tracking/jobs" -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($jobs.items.id -notcontains $job.id) { throw 'Completed video job is absent from history.' }
        Write-Output 'PASS Redis Stream video job, worker processing and PostgreSQL history'

        $csv = Invoke-WebRequest -Uri "$base/api/license-plates/export" -WebSession $session -SkipCertificateCheck -NoProxy -TimeoutSec 30
        if ($csv.StatusCode -ne 200) { throw 'CSV export failed.' }
        Write-Output 'PASS CSV export'
        Write-Output 'PASS full production stack smoke test'
    }
    finally { Pop-Location }
}
catch {
    if ($started) {
        & docker @composeArgs ps
        & docker @composeArgs logs --tail 50 backend ai_worker minio minio_init frontend proxy
    }
    throw
}
finally {
    if ($started) {
        & docker @composeArgs down --volumes --remove-orphans 2>&1 | Out-Null
        Write-Output "Removed isolated stack $project"
    }
    if (Test-Path -LiteralPath $certDir) {
        $resolvedDir = [IO.Path]::GetFullPath($certDir)
        $deployDir = [IO.Path]::GetFullPath((Join-Path $repoRoot 'deploy'))
        if (-not $resolvedDir.StartsWith($deployDir + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Refusing to remove certificates outside deploy directory.'
        }
        foreach ($path in @($certPath, $keyPath)) { if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force } }
        Remove-Item -LiteralPath $certDir
    }
}
