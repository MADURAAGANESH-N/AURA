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
$comparison = aura compare-evaluations $candidate --baseline-run $pin --db $db --ci
$verdictCode = $LASTEXITCODE
$comparison
if ($verdictCode -notin 0, 3, 4) { exit $verdictCode }
$result = $comparison | ConvertFrom-Json
if ($ReportPath) {
    Set-Content -LiteralPath $ReportPath -Value $comparison -Encoding utf8NoBOM
    if ($env:GITHUB_OUTPUT) { Add-Content -LiteralPath $env:GITHUB_OUTPUT -Value 'report_ready=true' }
}
if ($env:GITHUB_STEP_SUMMARY) {
    $coverage = if ($result.partial) { 'Partial' } else { 'Complete' }
    $lines = @(
        '## Protected baseline comparison'
        ''
        "**Verdict:** $($result.ci_verdict) · **Coverage:** $coverage"
        ''
        '| Comparison outcome | Fixtures |'
        '| --- | ---: |'
        foreach ($count in $result.summary.PSObject.Properties) {
            "| $($count.Name) | $($count.Value) |"
        }
        "| added | $($result.added.Count) |"
        "| missing | $($result.missing.Count) |"
        ''
        ('Baseline run: `{0}`' -f $result.baseline_run_id)
        ''
        ('Candidate run: `{0}`' -f $result.candidate_run_id)
    )
    Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value $lines -Encoding utf8NoBOM
}
exit $verdictCode
