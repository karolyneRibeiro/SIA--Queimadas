param(
    [switch]$BuildOnly,
    [string]$ReleaseNotes = 'Nova versão de teste do SIA-Queimadas'
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$mobileRoot = Join-Path $projectRoot 'mobile'
$androidRoot = Join-Path $mobileRoot 'android'
$versionFile = Join-Path $androidRoot 'app/prototype-version.properties'

if (-not $BuildOnly) {
    if ([string]::IsNullOrWhiteSpace($env:FIREBASE_APP_DISTRIBUTION_TESTERS)) {
        throw 'Defina FIREBASE_APP_DISTRIBUTION_TESTERS com os e-mails dos testadores antes de publicar.'
    }
    if ([string]::IsNullOrWhiteSpace($env:GOOGLE_APPLICATION_CREDENTIALS)) {
        $env:GOOGLE_APPLICATION_CREDENTIALS = Join-Path $projectRoot 'server/serviceAccountKey.json'
    }
    if (-not (Test-Path -LiteralPath $env:GOOGLE_APPLICATION_CREDENTIALS -PathType Leaf)) {
        throw 'Credencial Firebase não encontrada. Configure GOOGLE_APPLICATION_CREDENTIALS.'
    }
}

& npm.cmd --prefix $mobileRoot run typecheck
if ($LASTEXITCODE -ne 0) { throw 'TypeScript falhou; publicação cancelada.' }
& npm.cmd --prefix $mobileRoot run lint
if ($LASTEXITCODE -ne 0) { throw 'ESLint falhou; publicação cancelada.' }
& npm.cmd --prefix $mobileRoot test -- --runInBand
if ($LASTEXITCODE -ne 0) { throw 'Jest falhou; publicação cancelada.' }

if (-not $BuildOnly) {
    $current = (Get-Content -LiteralPath $versionFile -Raw).Trim()
    if ($current -notmatch '^versionCode=(\d+)$') {
        throw 'Formato inválido em prototype-version.properties.'
    }
    $next = [int]$Matches[1] + 1
    if ($next -ge 2100000000) { throw 'versionCode excedeu o limite do Android.' }
    Set-Content -LiteralPath $versionFile -Value "versionCode=$next" -Encoding ascii
    $env:FIREBASE_APP_DISTRIBUTION_NOTES = $ReleaseNotes
    Write-Output "Gerando e distribuindo a versão beta $next."
}

Push-Location $androidRoot
try {
    $gradleTasks = @(':app:assembleBeta')
    if (-not $BuildOnly) { $gradleTasks += ':app:appDistributionUploadBeta' }
    & .\gradlew.bat @gradleTasks --max-workers=2 --console=plain
    if ($LASTEXITCODE -ne 0) { throw 'Build ou upload Firebase falhou.' }
} finally {
    Pop-Location
}
