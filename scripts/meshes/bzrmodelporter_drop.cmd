@echo off
rem Drop .vdf/.sdf/.odf/.geo/.map files on this script to port them with BZRModelPorter
rem (DivisionByZero; included unchanged in battlezone\meshes\port_models.py).
rem Each file converts into a <name>_redux folder beside itself. Parts and textures
rem missing beside the file come from the detected Battlezone 1.5 install.
rem Extra BZRModelPorter options (--headlights, --scope True, ...) go in
rem bzrmodelporter_drop.args beside this script, one per line.
rem All options: python -m bztoolbox meshes port-legacy --help
setlocal
set "ARGS_FILE=%~dp0bzrmodelporter_drop.args"
set "PYTHONPATH=%~dp0..\..;%PYTHONPATH%"
if exist "%ARGS_FILE%" (
    python -m bztoolbox meshes port-legacy --game15 auto "@%ARGS_FILE%" %*
) else (
    python -m bztoolbox meshes port-legacy --game15 auto %*
)
echo.
pause
