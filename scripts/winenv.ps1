# Dot-source this in PowerShell from the project root:   . .\scripts\winenv.ps1
# Puts git, Icarus Verilog (C:\iverilog\bin) and the numpy-only venv on PATH for this shell.
$env:Path = "C:\iverilog\bin;C:\Program Files\Git\cmd;" + (Join-Path (Get-Location) ".venv-win\Scripts") + ";" + $env:Path
