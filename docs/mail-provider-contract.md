# Hivedeck Mail provider contract

The Inbox frontend is ready for an authenticated, provider-neutral mail adapter. No Gmail/Outlook/IMAP service is connected by this change. Local review remains available through the existing `/api/review` endpoints and is explicitly labeled as local; adding an email copy does not send mail.

## Endpoints on the configured local Command Centre

Every `/api/mail/*` endpoint verifies the signed-in account bearer token, scopes provider accounts/messages to that owner, and never returns provider credentials. Unknown/missing adapters return an explicit 404/501 instead of empty success. The UI never invents messages or connection success.

- `GET /api/mail/accounts` → `{accounts: [{id,address,name?,provider,status,error?}]}`. Status is `connected|syncing|error|disconnected`.
- `POST /api/mail/connect` accepts `{schema_version:1,provider:"gmail"|"outlook"|"imap",return_url}`. Gmail/Outlook return `{authorize_url}` pointing to the actual provider authorization host. Implement state + PKCE, a server callback, a configured exact-origin return URL allowlist, and least-privilege scopes. IMAP configuration belongs in backend secrets/settings, never the browser; return a clear setup-required error until configured.
- `GET /api/mail/messages?account_id=…&folder=…&cursor=…` → `{messages,counts,next_cursor}`. Canonical folders: `inbox,starred,sent,drafts,archive,trash`. Opaque pagination cursors are account/folder-scoped. This frontend searches currently loaded messages by sender/subject/body.
- `POST /api/mail/messages/action` accepts `{schema_version:1,account_id,message_id,op}`. Operations: `read,unread,star,unstar,archive,delete`. Delete moves to provider trash, never hard deletion. Return after provider acknowledgement so the next list read reflects the action.
- `POST /api/mail/send` accepts `{schema_version:1,account_id,to:string[],subject,body,reply_to_id?,idempotency_key}`. Validate recipients, ownership, reply membership and provider capabilities server-side. Return `{id,status:"sent"|"queued"}` only after acceptance. Preserve idempotency receipts and never replay ambiguous sends. The frontend does not auto-retry failed sends and retains the draft.
- `GET /api/mail/messages/:message_id/attachments/:attachment_id?account_id=…` verifies account, message and attachment ownership, scans the file and returns the binary with a safe MIME type and attachment disposition. The frontend supplies the bearer token and downloads the response, never a public credential-bearing URL.

## Canonical message

```json
{
  "id":"provider-message-id",
  "subject":"Subject",
  "from":"Sender <sender@example.com>",
  "to":["owner@example.com"],
  "body":"Plain text message body",
  "preview":"Short plain text preview",
  "received_at":"2026-11-29T04:00:00Z",
  "folder":"inbox",
  "unread":true,
  "starred":false,
  "attachments":[{"id":"attachment-id","name":"report.pdf","size":1024}]
}
```

The list adapter supplies the body for the reader. Render only plain text; sanitize HTML on the backend if conversion is needed. No remote email images or scripts are loaded. Map provider labels/folders internally rather than leaking Gmail/IMAP-specific structures. Store refresh tokens encrypted, user-scoped and server-only. Attachments must be scanned and served through authenticated owner-checked downloads; local-review attachments retain their existing download endpoint.

## Rollout checks

Verify provider OAuth callback ownership; two accounts cannot read each other's messages. Test pagination, actions, archive/trash, replies, failed sends and idempotency. Connect an account, read a real message, send to a test address, then read the sent message back. Until that real-provider check succeeds, treat this as a prepared frontend, not a connected mailbox.