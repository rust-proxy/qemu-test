$ErrorActionPreference = 'Stop'
try {
    foreach ($attempt in 1..60) {
        $vol = Get-Volume -FileSystemLabel QATEST -ErrorAction SilentlyContinue
        if ($vol.DriveLetter) { break }
        Start-Sleep -Seconds 2
    }
    if (!$vol.DriveLetter) { throw 'Missing QATEST report disk' }
    $root = "$($vol.DriveLetter):\"
    $run = (Get-Content -LiteralPath (Join-Path $root 'run.id') -Raw).Trim()
    $report = @{run=$run; arch=$env:PROCESSOR_ARCHITECTURE} | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $root 'result.json'), $report)
} finally {
    shutdown.exe /s /t 0
}
