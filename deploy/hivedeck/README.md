# Hivedeck's T3 in Docker

The deck's **Chat** tab connects to `http://127.0.0.1:3773`. This stack runs T3 Code
in a Linux container on that port, so **all chats, context, checkpoints and provider
sessions live in the Docker named volume `t3_home`** (`/home/sysadmin/.t3/userdata/
state.sqlite` inside the container) — not in the Windows user profile.

```
docker compose -f deploy/hivedeck/docker-compose.yml up -d
docker compose -f deploy/hivedeck/docker-compose.yml logs t3      # prints a pairing token
```

Pair the deck: open the Chat tab, and if a token is requested, paste the one printed
by the container (or use the pairing URL from the logs).

## Host command execution

`/var/run/docker.sock` is mounted into the container (the image user is in the
`docker` group). T3 agents can therefore run commands on the machine where Hivedeck
runs by starting short-lived helper containers with host mounts, e.g.:

```
docker run --rm -v C:/projects/hivedeck.ai:/host alpine sh -c "echo hello > /host/.run/probe.txt"
```

**Security:** Docker-socket access is effectively root-equivalent on the host. Only
trusted agents/threads should run in this container.

## The only host paths used

- `/var/run/docker.sock` — required for host command execution.
- `C:/projects/hivedeck.ai` — mounted at `/workspace` so agents can read/edit the project.
- `t3_home` (named Docker volume) — the **only** place T3 chat/context is stored.

The old host-based Hivedeck T3 store at `.run/t3-code-command-centre/userdata` is no
longer used by the deck once this container owns port 3773. It remains on disk as a
historical copy until you remove it.

## Locking the agent to Hivedeck

T3 has no policy that restricts projects to a folder, so two layers are used:

1. **`project-lock.py`** runs every minute via Task Scheduler task **"ChillAI T3 Project Lock"**.
   It archives every project in the deck's T3 state whose workspace root is not
   `C:\projects\hivedeck.ai`. Verified: extra folders added through the UI (Downloads, Contacts)
   were archived automatically and only Hivedeck stayed active. Refresh T3 after a change.
2. **`policy.json`** is a validated managed policy (`t3 policy check` passes). To install it,
   as Administrator copy it to `C:\Program Files\T3Code\policy.json` (or set the `Policy`
   registry value under `HKLM\SOFTWARE\Policies\T3Tools\T3Code`), then restart T3. It pins
   the runtime to `full-access` (shell/browser control stays), allows only the `opencode`
   provider, keeps LAN/iPad clients, and disables telemetry. The policy cannot be installed
   from this session because it needs admin rights.

Remove the lock by deleting the scheduled task and the policy file.

## Clear / isolation test

```
docker compose -f deploy/hivedeck/docker-compose.yml down -v
docker compose -f deploy/hivedeck/docker-compose.yml up -d
```

`-v` deletes `t3_home`, so the container starts with **zero threads and zero messages**.
Verify with the count command in the main status doc. The host's old `.run/.../statev2.sqlite`
is untouched by this — proving the chat/context is isolated inside Docker.
