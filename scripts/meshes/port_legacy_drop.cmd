@echo off
rem Same as bzrmodelporter_drop.cmd (kept for existing shortcuts): drop .vdf/.sdf/.odf/.geo/.map
rem files on this script to port them with BZRModelPorter into <name>_redux folders.
rem Extra options go in port_legacy_drop.args beside this script, one per line, e.g.
rem     --scopetype
rem     attached
rem All options: python -m bztoolbox meshes port-legacy --help
setlocal
set "ARGS_FILE=%~dp0port_legacy_drop.args"
set "PYTHONPATH=%~dp0..\..;%PYTHONPATH%"
if exist "%ARGS_FILE%" (
    python -m bztoolbox meshes port-legacy --game15 auto "@%ARGS_FILE%" %*
) else (
    python -m bztoolbox meshes port-legacy --game15 auto %*
)
echo.
pause
