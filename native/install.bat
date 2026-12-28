@echo off
chcp 65001 >nul
rem RUMH installer for Windows: copies lib\rumh to %LOCALAPPDATA%\rumh
rem and creates rumh.bat wrapper. Run from the extracted release folder
rem (or from the repo native\ folder). Arabic guide: docs\ويندوز.md
setlocal
set "SRC=%~dp0"
set "DEST=%LOCALAPPDATA%\rumh"
if not exist "%DEST%\lib\rumh" mkdir "%DEST%\lib\rumh"
if not exist "%DEST%\bin" mkdir "%DEST%\bin"

if exist "%SRC%lib\rumh\rumh.py" (
  rem inside extracted release package
  xcopy /E /I /Y /Q "%SRC%lib\rumh" "%DEST%\lib\rumh" >nul
) else if exist "%SRC%rumh.py" (
  rem inside repo native\ folder
  copy /Y "%SRC%rumh.py" "%DEST%\lib\rumh\" >nul
  copy /Y "%SRC%rumhc.py" "%DEST%\lib\rumh\" >nul
  copy /Y "%SRC%rumh_runtime.h" "%DEST%\lib\rumh\" >nul
  copy /Y "%SRC%..\converter\rumh_interpreter.py" "%DEST%\lib\rumh\" >nul
  xcopy /E /I /Y /Q "%SRC%stdlib" "%DEST%\lib\rumh\stdlib" >nul
  xcopy /E /I /Y /Q "%SRC%selfhost" "%DEST%\lib\rumh\selfhost" >nul
  xcopy /E /I /Y /Q "%SRC%examples" "%DEST%\lib\rumh\examples" >nul
) else (
  echo RUMH files not found next to install.bat
  exit /b 1
)

rem wrapper: find Python via py launcher first, then python
> "%DEST%\bin\rumh.bat" echo @echo off
>> "%DEST%\bin\rumh.bat" echo where py ^>nul 2^>nul ^&^& py -3 "%%~dp0..\lib\rumh\rumh.py" %%* ^&^& exit /b %%ERRORLEVEL%%
>> "%DEST%\bin\rumh.bat" echo python "%%~dp0..\lib\rumh\rumh.py" %%*

echo RUMH installed in %DEST%
echo Try: "%DEST%\bin\rumh.bat" version
echo To add rumh to PATH run install.ps1 in PowerShell, or add %DEST%\bin manually.
endlocal
