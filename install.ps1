# Installs Clawd on Windows 10 and 11, for you only, without administrator rights.
#   irm https://raw.githubusercontent.com/shadow1477298/clawd/main/install.ps1 | iex
# From a copy you downloaded, options go to clawd/setup.py:  .\install.ps1 --local --yes
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
function Install-Clawd($options, $here) {
    $repo = if ($env:CLAWD_REPO) { $env:CLAWD_REPO } else { 'shadow1477298/clawd' }
    $data = if ($env:CLAWD_HOME) { $env:CLAWD_HOME } else { Join-Path $env:LOCALAPPDATA 'ClawdDesktop' }
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host 'Getting uv, which brings the right Python (https://docs.astral.sh/uv)'
        powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex'
        if ($LASTEXITCODE) { throw 'uv could not be installed.' }
    }
    New-Item -ItemType Directory -Force $data | Out-Null
    $new = Join-Path $data ('.new-' + [guid]::NewGuid().ToString('N').Substring(0, 6))
    New-Item -ItemType Directory $new | Out-Null
    try {
        if ($here -and (Test-Path "$here\clawd\app.py")) { $from = $here }
        else {
            Invoke-WebRequest -UseBasicParsing "https://github.com/$repo/archive/refs/heads/main.zip" -OutFile "$new\clawd.zip"
            Expand-Archive "$new\clawd.zip" "$new\zip"
            $from = (Get-ChildItem "$new\zip" -Directory | Select-Object -First 1).FullName
        }
        $python = "$data\venv\Scripts\python.exe"
        if (Test-Path "$data\app\clawd\app.py") { & $python "$data\app\clawd\app.py" --quit; Start-Sleep 2 }
        Write-Host "Python and Clawd's packages (about 0.5 GB)"
        if (-not (Test-Path $python)) { uv venv -q --python 3.12 "$data\venv"; if ($LASTEXITCODE) { throw 'Python could not be installed.' } }
        uv pip install -q --python $python --overrides "$from\overrides.txt" -r "$from\requirements.txt"
        if ($LASTEXITCODE) { throw 'The packages could not be installed.' }
        if (Test-Path "$data\app") { Remove-Item -Recurse -Force "$data\app" }
        New-Item -ItemType Directory "$data\app" | Out-Null
        Copy-Item -Recurse "$from\clawd", "$from\LICENSE", "$from\requirements.txt", "$from\overrides.txt" "$data\app"
    }
    finally { Remove-Item -Recurse -Force $new }
    & $python "$data\app\clawd\setup.py" @options
}
Install-Clawd $args $PSScriptRoot
