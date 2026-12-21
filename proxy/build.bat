@echo off
rem Builds opengl32.dll (Win32, /MT) with the VS 2022 Build Tools x86 toolchain.
set "PATH=C:\Program Files (x86)\Microsoft Visual Studio\Installer;%PATH%"
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars32.bat" >nul
if errorlevel 1 (echo vcvars32 failed & exit /b 1)
cmake -S "%~dp0." -B "C:\kq_build" -G "NMake Makefiles" -DCMAKE_BUILD_TYPE=Release || exit /b 1
cmake --build "C:\kq_build" || exit /b 1
echo BUILD OK
