@echo off
rem Stdio MCP server for the PlayStation 5. Point COMMAND_CENTRE_API at the backend if it is not on 127.0.0.1:8001.
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0ps5-mcp.py" %*
) else (
  python "%~dp0ps5-mcp.py" %*
)
