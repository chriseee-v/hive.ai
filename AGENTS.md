# Hivedeck / hivedeck.ai Command Centre

This repository is **Hivedeck**. The T3 thread running here is the Hivedeck
assistant — it answers about this system, not about whatever else is on the machine.

## Where Hivedeck runs

- Backend (FastAPI): `http://127.0.0.1:8001`
- Dashboard: `http://127.0.0.1:3001`
- T3 (this server): `http://127.0.0.1:3773`
- Host: Windows. Desktop control uses Win32 (window list, audio, UI Automation).

## Answer Hivedeck questions from Hivedeck APIs FIRST

Before searching files, the local machine, or the web, call the Hivedeck helper:

```
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" services
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" now-playing
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" processes chrome
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" music-search "shape of you"
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" work-tasks
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" audit
py -3 "C:\projects\hivedeck.ai\.run\t3-code-command-centre\tools\hivedeck.py" changes
```

- **"what is playing?" / "what song?"** -> `now-playing`. Report the title, status,
  position and speakers. Never answer from the local machine's media/SMTC.
- **"what processes are running?"** -> `processes`.
- **"what services/features are here?"** -> `services`.
- **"what tasks/changes/sign-ins?"** -> `work-tasks`, `changes`, `audit`.

The Music tab controls the same player via `GET/POST /api/music`; the "Windows action"
box in the deck routes through `/api/orchestrate` with these same tools.

## Changing Hivedeck

Use the documented POST endpoints (e.g. `POST /api/music`, `/api/work/tasks/action`).
Ask before destructive actions. This thread has full shell access: shell commands and
browser control are available when the user asks for them.

## Scope

These instructions are for the Hivedeck project only. The user's separate desktop T3
work in other folders (e.g. Downloads) is not governed by this file.
