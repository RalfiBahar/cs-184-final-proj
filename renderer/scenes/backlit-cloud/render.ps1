param(
 [string]$Executable = (Join-Path $PSScriptRoot '..\..\out\build\x64-Release\pathtracer.exe'),
 [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\..\renders\backlit-cloud'),
 [int]$Samples = 256,
 [int]$Size = 256
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
foreach ($mode in @('g0','g05','g08','vacuum')) {
 & $Executable -s $Samples -l 1 -t 1 -m 6 -a 0 0 -r $Size $Size `
  -c (Join-Path $PSScriptRoot 'backlit.cam') -v (Join-Path $PSScriptRoot "backlit_$mode.vol") `
  -f (Join-Path $OutputDirectory "$mode.png") (Join-Path $PSScriptRoot 'backlit.dae')
 if ($LASTEXITCODE -ne 0) { throw "Render failed: $mode" }
}
