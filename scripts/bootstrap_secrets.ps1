$ErrorActionPreference = 'Stop'
$secretDir = Join-Path (Split-Path -Parent $PSScriptRoot) '.secrets'
New-Item -ItemType Directory -Force -Path $secretDir | Out-Null

function New-SecretFile([string]$Name) {
    $path = Join-Path $secretDir $Name
    if (-not (Test-Path -LiteralPath $path)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $value = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','A').Replace('/','B')
        [IO.File]::WriteAllText($path, $value, [Text.UTF8Encoding]::new($false))
    }
}

'postgres_password','app_db_password','grafana_db_password','grafana_admin_password','nginx_password' | ForEach-Object { New-SecretFile $_ }
Write-Output 'Secretos locales preparados; los valores no se muestran y .secrets está ignorado por Git.'
