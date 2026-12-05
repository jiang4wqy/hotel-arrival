param([ValidateRange(1, 65535)][int]$Port = 8765)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$credentialPath = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'HotelArrivalDesk/deepseek-key.dpapi'
if ((Test-Path -LiteralPath $credentialPath) -and -not $env:HOTELARRIVAL_DEEPSEEK_API_KEY) {
    & (Join-Path $PSScriptRoot 'deepseek.ps1') Load | Out-Null
}
Push-Location $project
try {
    & py -3.12 -B local_demo.py --port $Port
    exit $LASTEXITCODE
} finally { Pop-Location }
