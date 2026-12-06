param(
  [string]$Executable = (Join-Path $PSScriptRoot '..\..\out\build\x64-Release\pathtracer.exe'),
  [string]$OutputDirectory = (Join-Path $PSScriptRoot '..\..\renders\window-shafts'),
  [int]$Samples = 384,
  [int]$Width = 480,
  [int]$Height = 360,
  [int]$Threads = 4
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
foreach ($mode in @('no-fog','fog')) {
  $settings = if ($mode -eq 'fog') { 'window_shafts.vol' } else { 'window_shafts_vacuum.vol' }
  & $Executable -s $Samples -l 1 -t $Threads -m 4 -a 0 0 -r $Width $Height `
    -c (Join-Path $PSScriptRoot 'window_shafts.cam') -v (Join-Path $PSScriptRoot $settings) `
    -f (Join-Path $OutputDirectory "$mode.png") (Join-Path $PSScriptRoot 'window_shafts.dae')
  if ($LASTEXITCODE -ne 0) { throw "Render failed: $mode" }
}
