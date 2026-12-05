param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Save', 'Load', 'Check')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$stateDir = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'HotelArrivalDesk'
$keyPath = Join-Path $stateDir 'deepseek-key.dpapi'

if ($Action -eq 'Save') {
    $secret = Read-Host 'DeepSeek API key' -AsSecureString
    if ($secret.Length -eq 0) { throw 'Empty API key.' }
    try {
        $encrypted = ConvertFrom-SecureString -SecureString $secret
        [IO.Directory]::CreateDirectory($stateDir) | Out-Null
        $tempPath = Join-Path $stateDir ([IO.Path]::GetRandomFileName())
        try {
            [IO.File]::WriteAllText($tempPath, $encrypted)
            if ([IO.File]::Exists($keyPath)) {
                [IO.File]::Replace($tempPath, $keyPath, [System.Management.Automation.Language.NullString]::Value)
            } else {
                [IO.File]::Move($tempPath, $keyPath)
            }
        } finally {
            if ([IO.File]::Exists($tempPath)) { [IO.File]::Delete($tempPath) }
        }
    } finally { $secret.Dispose() }
    Write-Output 'HotelArrival credential saved.'
    return
}

$secret = ConvertTo-SecureString -String ([IO.File]::ReadAllText($keyPath))
try {
    $credential = [pscredential]::new('HotelArrival', $secret)
    if ($Action -eq 'Load') {
        $env:HOTELARRIVAL_DEEPSEEK_API_KEY = $credential.GetNetworkCredential().Password
        Write-Output 'HotelArrival credential loaded for this shell.'
        return
    }
    $headers = @{ Authorization = 'Bearer ' + $credential.GetNetworkCredential().Password }
    $response = Invoke-RestMethod -Method Get -Uri 'https://api.deepseek.com/models' -Headers $headers -MaximumRedirection 0 -TimeoutSec 20
    if (@($response.data | Where-Object { $_.id }).Count -eq 0) {
        throw 'DeepSeek returned an empty model list.'
    }
    Write-Output 'DeepSeek model-list authentication verified.'
} finally { $secret.Dispose() }
