param([string]$Endpoint = 'unix:///var/run/docker.sock', [string]$ReportPath)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$pin = $env:AURA_BASELINE_RUN
if ($pin -cnotmatch '^[0-9a-f]{64}$') { throw 'Missing or invalid baseline pin' }
$imageRef = 'python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d'
$work = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid()))
$db = Join-Path $work.FullName 'runner.db'
aura import-baseline (Join-Path $PSScriptRoot 'baseline.json') --expected-run $pin --db $db
if ($LASTEXITCODE) { exit $LASTEXITCODE }
docker --host $Endpoint pull $imageRef
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$report = aura evaluate-fixtures --endpoint $Endpoint --image $imageRef --logs "$work/logs" --db $db
if ($LASTEXITCODE -notin 0, 2) { exit $LASTEXITCODE }
$candidate = ($report | ConvertFrom-Json).run_id
& "$PSScriptRoot/publish-comparison.ps1" -DatabasePath $db -Pin $pin -Candidate $candidate -ReportPath $ReportPath
exit $LASTEXITCODE
