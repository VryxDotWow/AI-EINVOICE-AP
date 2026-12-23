@echo off
setlocal
cd /d "%~dp0\.."
title VRYX GL Code Approval and Mapping Repair
python "%~dp0GL_Code_Approval_Mapping_Repair.py"
if errorlevel 1 (
  echo.
  echo Utility stopped. Check the error message above.
  pause
)
endlocal
