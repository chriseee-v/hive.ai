@echo off
rem Stdio MCP server for Blueprints. Point COMMAND_CENTRE_API at the backend if it is not on 127.0.0.1:8001.
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0blueprint-mcp.py" %*
) else (
  python "%~dp0blueprint-mcp.py" %*
)
