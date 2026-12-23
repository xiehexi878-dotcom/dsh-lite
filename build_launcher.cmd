@echo off
chcp 65001 >nul
rem Compile the tiny C# launcher with the .NET Framework compiler that ships with Windows.
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo csc.exe not found. You can still run: python dsh_lite.py --help
  exit /b 1
)
"%CSC%" /nologo /codepage:65001 /optimize+ /target:exe /out:"%~dp0dsh.exe" "%~dp0launcher.cs"
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)
echo Built %~dp0dsh.exe
exit /b 0
