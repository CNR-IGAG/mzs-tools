@echo off
REM Provisioning of the Windows VM of docker/dockur-win11.yml: dockur copies this folder to C:\OEM and runs this
REM script at the end of the unattended installation. Output is logged to C:\OEM\install.log.
REM Installs QGIS (OSGeo4W: LTR and latest), a JRE (Access database export), an OpenSSH server used by
REM `just test-windows` (key authentication only, key in C:\OEM\authorized_keys, written by `just win-up`)
REM and links the plugin of the shared folder in the QGIS profiles.
call :main > "%SystemDrive%\OEM\install.log" 2>&1
exit /b

:main
setlocal
set "OEM=%SystemDrive%\OEM"
set "OSGEO4W_ROOT=C:\OSGeo4W"
set "OSGEO4W_PACKAGES=qgis-ltr,qgis,python3-pip"
set "OSGEO4W_URL=https://download.osgeo.org/osgeo4w/v2/osgeo4w-setup.exe"
set "OSGEO4W_SITE=https://download.osgeo.org/osgeo4w/v2/x86_64/"
REM % must be escaped as %% in URLs
set "JRE_URL=https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5.1%%2B2/OpenJDK25U-jre_x64_windows_hotspot_25.0.5.1_2.msi"
set "OPENSSH_URL=https://github.com/PowerShell/Win32-OpenSSH/releases/download/10.4.0.0p1-Preview/OpenSSH-Win64-v10.4.0.0.msi"

echo %DATE% %TIME% provisioning started

REM paths of the test projects can exceed 260 characters
reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f

REM JRE before the OpenSSH server: its sessions get JAVA_HOME
if not exist "%OEM%\jre.msi" curl.exe -fsSL -o "%OEM%\jre.msi" "%JRE_URL%"
msiexec /i "%OEM%\jre.msi" ADDLOCAL=FeatureMain,FeatureEnvironment,FeatureJarFileRunWith,FeatureJavaHome /quiet /norestart
echo JRE installer exit code %ERRORLEVEL%

if not exist "%OEM%\osgeo4w-setup.exe" curl.exe -fsSL -o "%OEM%\osgeo4w-setup.exe" "%OSGEO4W_URL%"
"%OEM%\osgeo4w-setup.exe" --quiet-mode --advanced --autoaccept --site "%OSGEO4W_SITE%" --root "%OSGEO4W_ROOT%" ^
    --local-package-dir "%OSGEO4W_ROOT%\packages" --packages %OSGEO4W_PACKAGES%
echo OSGeo4W installer exit code %ERRORLEVEL%

if not exist "%OEM%\openssh.msi" curl.exe -fsSL -o "%OEM%\openssh.msi" "%OPENSSH_URL%"
msiexec /i "%OEM%\openssh.msi" ADDLOCAL=Server,Client /quiet /norestart
echo OpenSSH installer exit code %ERRORLEVEL%
sc config sshd start= auto
REM the first start creates %ProgramData%\ssh with the host keys and sshd_config
net start sshd
net stop sshd
REM administrators (the dockur user is one) use administrators_authorized_keys, which must be writable only by
REM Administrators (S-1-5-32-544) and SYSTEM (S-1-5-18)
copy /y "%OEM%\authorized_keys" "%ProgramData%\ssh\administrators_authorized_keys"
icacls "%ProgramData%\ssh\administrators_authorized_keys" /inheritance:r /grant *S-1-5-32-544:F /grant *S-1-5-18:F
REM key authentication only; prepended, the default sshd_config ends with a Match block
powershell -NoProfile -Command "$f = \"$env:ProgramData\ssh\sshd_config\"; Set-Content $f (@('PasswordAuthentication no') + (Get-Content $f))"
netsh advfirewall firewall add rule name="OpenSSH Server (mzs-tools)" dir=in action=allow protocol=TCP localport=22
net start sshd

REM plugin of the shared folder (host home directory, drive Z: mapped by dockur, see dockur-win11.yml) linked in
REM the QGIS 3 and QGIS 4 profiles
for %%V in (QGIS3 QGIS4) do (
    if not exist "%APPDATA%\QGIS\%%V\profiles\default\python\plugins\" mkdir "%APPDATA%\QGIS\%%V\profiles\default\python\plugins"
    mklink /D "%APPDATA%\QGIS\%%V\profiles\default\python\plugins\mzs_tools" "Z:\GIT\mzs-tools\mzs_tools"
)

echo %DATE% %TIME% provisioning finished
endlocal
exit /b
