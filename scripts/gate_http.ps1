# Phase 2a gate: run one investigation through the HTTP API and print the
# evidence that matters. Requires the backend on 127.0.0.1:8000.
$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:8000"
$subject = "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73"

$health = Invoke-RestMethod "$base/api/health"
Write-Output "health: mode=$($health.mode) fireworks_key=$($health.keys.fireworks) trongrid_key=$($health.keys.trongrid)"
Write-Output "lanes: auto=$($health.lanes.auto) fast=$($health.lanes.fast)"

$body = @{ subject = $subject } | ConvertTo-Json
$started = Invoke-RestMethod -Method Post -Uri "$base/api/investigate" -ContentType "application/json" -Body $body
Write-Output "investigation: $($started.investigation_id) mode=$($started.mode)"

$deadline = (Get-Date).AddSeconds(150)
$response = $null
do {
    Start-Sleep -Milliseconds 900
    $response = Invoke-RestMethod "$base/api/investigations/$($started.investigation_id)"
} while ($null -eq $response.result -and (Get-Date) -lt $deadline)

if ($null -eq $response.result) {
    Write-Output "TIMEOUT waiting for result"
    exit 1
}

$result = $response.result
Write-Output ""
Write-Output "status=$($result.status) band=$($result.verdict.band) score=$($result.verdict.score) confidence=$($result.verdict.confidence)"
Write-Output "claims_total=$($result.metrics.claims_total) claims_kept=$($result.metrics.claims_kept) claims_dropped=$($result.metrics.claims_dropped)"
Write-Output "wall_clock_ms=$($result.metrics.wall_clock_ms) llm_turns=$($result.metrics.llm_turns) tool_calls=$($result.metrics.tool_calls) cost_usd_est=$($result.metrics.cost_usd_est)"
Write-Output "coverage=$($result.coverage | ConvertTo-Json -Compress -Depth 6)"
Write-Output ""
Write-Output "routing log:"
$result.routing_log | Format-Table turn, task, lane_requested, model_served, tokens_in, tokens_out, tokens_cached, latency_ms, cost_usd_est -AutoSize | Out-String
Write-Output ""
Write-Output "claims:"
foreach ($claim in $result.claims) {
    Write-Output ("  {0} [{1}/{2}] {3}  <{4}>" -f $claim.claim_id, $claim.claim_type, $claim.confidence, $claim.text, ($claim.evidence_ids -join ","))
}
Write-Output ""
Write-Output "dropped:"
$result.validation.dropped | ConvertTo-Json -Depth 4
