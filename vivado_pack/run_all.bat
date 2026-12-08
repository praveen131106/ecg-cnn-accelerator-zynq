@echo off
rem run_all.bat - build the ZedBoard bitstream: synth -> impl -> bitstream, one step at a time.
rem Usage: open cmd.exe (not PowerShell), then
rem    call <Vivado install folder>\2023.2\settings64.bat     (only if "vivado" is not on PATH)
rem    cd <folder>\vivado_pack
rem    run_all.bat
rem Stops at the first step that fails. Logs: logs\vivado_step*.log

setlocal EnableDelayedExpansion
cd /d "%~dp0"
where vivado >nul 2>nul
if errorlevel 1 (
  echo ERROR: vivado is not on PATH. Run: call ^<Vivado install folder^>\2023.2\settings64.bat first.
  exit /b 1
)
if not exist logs mkdir logs

for %%S in (step1_synth step2_impl step3_bit) do (
  echo.
  echo ===== %%S  started !date! !time! =====
  call vivado -mode batch -nojournal -log "logs\vivado_%%S.log" -source "scripts\%%S.tcl"
  if errorlevel 1 (
    echo.
    echo ===== FAILED at %%S - see logs\vivado_%%S.log =====
    exit /b 1
  )
  if /i "%%S"=="step1_synth" (
    if not exist "logs\vivado_step1_synth.log" (
      echo ===== FAILED: log check - logs\vivado_step1_synth.log not found =====
      exit /b 1
    )
    rem real warning lines only: lines STARTING with "WARNING: [Synth 8-311]", and lines starting with
    rem "WARNING: [Synth 8-3848]" that point into rtl\ - Vivado IP such as vio_0/sl_iport0 is excluded
    findstr /b /l /c:"WARNING: [Synth 8-311]" "logs\vivado_step1_synth.log"
    if not errorlevel 1 (
      echo ===== FAILED: log check - "WARNING: [Synth 8-311]" lines in logs\vivado_step1_synth.log =====
      exit /b 1
    )
    findstr /b /l /c:"WARNING: [Synth 8-3848]" "logs\vivado_step1_synth.log" | findstr /l /c:"/rtl/" | findstr /v /c:"vio_0" /c:"sl_iport"
    if not errorlevel 1 (
      echo ===== FAILED: log check - "WARNING: [Synth 8-3848] ... does not have driver" in rtl\ in logs\vivado_step1_synth.log =====
      exit /b 1
    )
  )
  echo ===== %%S  finished !date! !time! =====
)
echo.
echo ALL STEPS DONE. Bitstream: build\top_board.bit   Probes: build\top_board.ltx
echo Check reports\impl_summary.txt (WNS must be ^>= 0) before using the bitstream.
endlocal
