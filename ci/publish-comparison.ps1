param(
    [Parameter(Mandatory)][string]$DatabasePath,
    [Parameter(Mandatory)][string]$Pin,
    [Parameter(Mandatory)][string]$Candidate,
    [string]$ReportPath,
    [string]$Heading = 'Protected baseline comparison'
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$comparison = aura compare-evaluations $candidate --baseline-run $pin --db $DatabasePath --ci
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
        "## $Heading"
        ''
        "**Verdict:** $($result.ci_verdict) · **Coverage:** $coverage · **Exit code:** $verdictCode"
        ''
        '| Comparison outcome | Fixtures |'
        '| --- | ---: |'
        foreach ($count in $result.summary.PSObject.Properties) {
            "| $($count.Name) | $($count.Value) |"
        }
        "| added | $($result.added.Count) |"
        "| missing | $($result.missing.Count) |"
        ''
        $regressed = @($result.fixtures | Where-Object status -eq 'regressed')
        if ($regressed.Count) {
            '### Regressed fixtures'
            ''
            foreach ($fixture in $regressed) { '- `{0}`' -f $fixture.fixture_id }
            ''
        }
        if ($result.missing.Count) {
            '### Missing fixtures'
            ''
            foreach ($name in $result.missing) { '- `{0}`' -f $name }
            ''
        }
        ('Baseline run: `{0}`' -f $result.baseline_run_id)
        ''
        ('Candidate run: `{0}`' -f $result.candidate_run_id)
    )
    Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value $lines -Encoding utf8NoBOM
}
exit $verdictCode
