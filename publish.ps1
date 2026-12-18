$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# Arizona stays on UTC-7. This PC is on Pacific time, so the task starts at 4:01pm local.
# In summer that is an hour early; wait until 5:01pm Arizona. After that time, publish immediately.
$arizona = [DateTime]::UtcNow.AddHours(-7)
$target = $arizona.Date.AddHours(17).AddMinutes(1)
$wait = ($target - $arizona).TotalSeconds
if ($wait -gt 30 -and $wait -lt 5400) {
  Start-Sleep -Seconds ([int]$wait)
}
python refresh.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
git add jobs.json jobs.js
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) { exit 0 }
git -c user.name="mpontzius77" -c user.email="mpontzius77@users.noreply.github.com" commit -m "Update open calls"
git push
