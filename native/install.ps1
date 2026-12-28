# مثبّت رُمح RUMH لWindows: يثبّت في %LOCALAPPDATA%\rumh
# ويضيف مجلد bin إلى PATH الخاص بالمستخدم.
# الاستعمال من مجلد الحزمة المستخرجة أو مجلد native في المستودع:
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Dest = Join-Path $env:LOCALAPPDATA "rumh"
$Lib = Join-Path $Dest "lib\rumh"
$Bin = Join-Path $Dest "bin"
New-Item -ItemType Directory -Force -Path $Lib, $Bin | Out-Null

if (Test-Path (Join-Path $Src "lib\rumh\rumh.py")) {
    Copy-Item -Recurse -Force (Join-Path $Src "lib\rumh\*") $Lib
} elseif (Test-Path (Join-Path $Src "rumh.py")) {
    Copy-Item -Force (Join-Path $Src "rumh.py") $Lib
    Copy-Item -Force (Join-Path $Src "rumhc.py") $Lib
    Copy-Item -Force (Join-Path $Src "rumh_runtime.h") $Lib
    Copy-Item -Force (Join-Path $Src "..\converter\rumh_interpreter.py") $Lib
    Copy-Item -Recurse -Force (Join-Path $Src "stdlib") $Lib
    Copy-Item -Recurse -Force (Join-Path $Src "selfhost") $Lib
    Copy-Item -Recurse -Force (Join-Path $Src "examples") $Lib
} else {
    throw "لم أجد ملفات رُمح بجانب install.ps1"
}

$Wrapper = @"
@echo off
where py >nul 2>nul && py -3 "%~dp0..\lib\rumh\rumh.py" %* && exit /b %ERRORLEVEL%
python "%~dp0..\lib\rumh\rumh.py" %*
"@
Set-Content -Path (Join-Path $Bin "rumh.bat") -Value $Wrapper -Encoding ASCII

# إضافة bin إلى PATH المستخدم إن لم تكن موجودة
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($UserPath -split ";") -notcontains $Bin) {
    $NewPath = if ($UserPath) { "$UserPath;$Bin" } else { $Bin }
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    $env:Path = "$env:Path;$Bin"
    Write-Host "أُضيف $Bin إلى PATH. افتح طرفية جديدة ليظهر أمر rumh."
}

Write-Host "تم تثبيت رُمح RUMH في $Dest"
Write-Host "جرّب: rumh version"
Write-Host "تحتاج أيضاً مترجم C: ثبّت MSYS2 ثم حزمة mingw-w64-x86_64-gcc،"
Write-Host "وأضف C:\msys64\mingw64\bin إلى PATH. التفاصيل في docs\ويندوز.md"
