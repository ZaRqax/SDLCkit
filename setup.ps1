# Forward scoped setup options to the same renderer used by setup.sh.
$ErrorActionPreference = 'Stop'
$renderer = Join-Path $PSScriptRoot 'scripts/render-harness.py'
$kitPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (Test-Path -LiteralPath $kitPython -PathType Leaf) {
    & $kitPython -X utf8 -B $renderer @args
} elseif (Get-Command python -CommandType Application -ErrorAction SilentlyContinue) {
    & python -X utf8 -B $renderer @args
} elseif (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
    & py -3 -X utf8 -B $renderer @args
} else {
    throw 'Install Python 3.10+ and the packages in requirements.txt before running setup.'
}
exit $LASTEXITCODE
