$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$log = Join-Path $PSScriptRoot "publish.log"
function Write-Log($message) {
  $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
  Add-Content -Path $log -Value $line
}
Write-Log "Publish started."
try {
  # Arizona stays on UTC-7. This PC is on Pacific time, so the task starts at 4:01pm local.
  # In summer that is an hour early; wait until 5:01pm Arizona. After that time, publish immediately.
  $arizona = [DateTime]::UtcNow.AddHours(-7)
  $target = $arizona.Date.AddHours(17).AddMinutes(1)
  $wait = ($target - $arizona).TotalSeconds
  if ($wait -gt 30 -and $wait -lt 5400) {
    Write-Log ("Waiting {0} seconds until 5:01pm Arizona." -f [int]$wait)
    Start-Sleep -Seconds ([int]$wait)
  }
  python refresh.py
  if ($LASTEXITCODE -ne 0) {
    Write-Log ("Refresh failed with exit code {0}." -f $LASTEXITCODE)
    exit $LASTEXITCODE
  }
  git add jobs.json jobs.js
  git diff --cached --quiet
  if ($LASTEXITCODE -eq 0) {
    Write-Log "No change in the open calls."
    exit 0
  }
  git -c user.name="mpontzius77" -c user.email="mpontzius77@users.noreply.github.com" commit -m "Update open calls"
  git push
  Write-Log "Published."
} catch {
  Write-Log ("Publish failed: " + $_.Exception.Message)
  throw
}
