# Hivedeck data, logs and storage plan

## Current facts (measured on EC2)

| Item | Value |
|---|---|
| EC2 disk | **28 GB total, 20 GB free** (31% used) |
| `hivedeck-backend-data` (JSON stores, logs) | 167 MB |
| `hive-deck-src` (app + build output) | 712 MB |
| `hivedeck-hub-src` | 124 MB |
| `.t3` (T3 Code runtime) | 648 MB |
| PostgreSQL on EC2 | **not installed** |
| Supabase project | already configured (`SUPABASE_URL`, publishable + secret key) |

## Recommendation: use the Supabase you already have

Your Supabase project is a **free managed Postgres**. It already holds chat threads, messages and profiles, and we now use it for:

| Data | Table | Purpose |
|---|---|---|
| Accounts | Supabase `auth.users` + `profiles` | Email/password signup and login, owner identity |
| Invites | `hivedeck_invites` | Pairing code, `expires_at`, `used_at`, URL, owner |
| Logs | `hivedeck_logs` | Timestamp, source, level, message, metadata, user |

Migration: [supabase/migrations/0001_hivedeck_cloud.sql](../supabase/migrations/0001_hivedeck_cloud.sql)

Benefits: zero EC2 disk usage, no backups to manage, RLS owner policies, queryable from the deck, free within your existing tier.

### One remaining step
Creating tables needs DDL, which the service-role REST key cannot do. Apply the migration once in the Supabase SQL editor, or with:

```bash
psql "$SUPABASE_DB_URL" -f supabase/migrations/0001_hivedeck_cloud.sql
```

Until then, the backend writes invites and logs to a local JSONL fallback (`cloud-fallback.jsonl`) so nothing breaks.

## Why not the alternatives?

| Option | Free? | Tradeoff for Hivedeck |
|---|---|---|
| **Self-hosted Postgres on EC2** | Software free; uses EC2 disk (~300–500 MB install + data) | You own backups, upgrades, security, and disk growth. 20 GB free today is plenty for a small DB, but it is work you don't need. |
| **S3 / object storage** | Small free tier, then paid | Good for blobs/backups, bad for queries. Logs in S3 are hard to search; invite expiry needs a queryable row. Use it only for file/attachment backups. |
| **Local JSON files** | Free | Already used for some stores, but no concurrency, no owner auth, no querying. Fine for settings, not for users/logs. |

## Expected growth

- Logs: at ~1k lines/day with ~200 bytes each, that is ~200 KB/day, ~6 MB/month. Supabase free tier handles this easily; EC2 disk would take years to fill.
- Invites: tiny — a few hundred rows.
- Profiles: one row per user.

## Security notes

- Never store plaintext passwords. Supabase Auth stores hashed credentials; the backend only passes them to `/auth/v1/signup` and `/auth/v1/token`.
- The service-role key (`SUPABASE_SECRET_KEY`) stays on EC2 only, never in browser bundles.
- RLS restricts users to their own invite/log rows; service role bypasses for the backend.
- The deck's public login gate uses a signed HttpOnly cookie (30 days) and a separate n8n gate on port 5680.
