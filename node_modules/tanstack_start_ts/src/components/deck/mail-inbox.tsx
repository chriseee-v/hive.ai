import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { z } from "zod";
import { Archive, ArrowLeft, Check, FileText, Inbox, Link2, LoaderCircle, Mail, MailCheck, MailOpen, Paperclip, Pencil, Plus, RefreshCw, Reply, Search, Send, Star, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { supabase } from "@/integrations/supabase/client";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { mailAccountSchema, mailAuthorizationUrl, mailPageSchema, mailSendSchema, type MailAccount, type MailMessage } from "@/lib/mail";
import { cn } from "@/lib/utils";

const API = typeof window !== "undefined" ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}` : "http://127.0.0.1:8001";
type ReviewItem = { id: string; subject: string; from: string; body: string; folder: string; decision: string | null; decision_note: string; attachments: MailMessage["attachments"]; created_at: string };
const field = "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-sm outline-none focus:border-foreground";
const dateLabel = (date: string) => { const parsed = new Date(date); return Number.isNaN(parsed.getTime()) ? "" : parsed.toLocaleDateString([], { month: "short", day: "numeric" }); };
async function request(path: string, body?: unknown) {
  const headers: Record<string, string> = {};
  if (path.startsWith("/api/mail/")) {
    const { data, error } = await supabase.auth.getSession();
    if (error) throw error;
    if (!data.session) throw new Error("Sign in to connect or read a mail account.");
    headers["Authorization"] = `Bearer ${data.session.access_token}`;
  }
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`${API}${path}`, { headers, ...(body !== undefined ? { method: "POST", body: JSON.stringify(body) } : {}) });
  const value = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (path.startsWith("/api/mail/") && [404, 405, 501].includes(response.status)) throw new Error("Mail connection is not available on your Command Centre yet.");
    throw new Error(typeof value.detail === "string" ? value.detail : `Could not read mail (${response.status}).`);
  }
  return value;
}

export function InboxView() {
  const [accounts, setAccounts] = useState<MailAccount[]>([]);
  const [account, setAccount] = useState("local");
  const [folder, setFolder] = useState("inbox");
  const [messages, setMessages] = useState<MailMessage[]>([]);
  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [cursor, setCursor] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [mobileReading, setMobileReading] = useState(false);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [connectOpen, setConnectOpen] = useState(false);
  const [provider, setProvider] = useState("gmail");
  const [connectError, setConnectError] = useState("");
  const [composeOpen, setComposeOpen] = useState(false);
  const [draft, setDraft] = useState({ to: "", from: "local chat", subject: "", body: "", replyId: "" });
  const [note, setNote] = useState("");
  const sendReceipt = useRef<{ fingerprint: string; key: string } | null>(null);
  const local = account === "local";
  const current = messages.find((message) => message.id === selected);
  const currentReview = reviews.find((message) => message.id === selected);
  const activeAccount = accounts.find((item) => item.id === account);
  const folders = local ? [{ id: "inbox", label: "Inbox", icon: Inbox }, { id: "all", label: "All items", icon: Mail }, { id: "approved", label: "Approved", icon: MailCheck }, { id: "removed", label: "Removed", icon: Trash2 }] : [{ id: "inbox", label: "Inbox", icon: Inbox }, { id: "starred", label: "Starred", icon: Star }, { id: "sent", label: "Sent", icon: Send }, { id: "drafts", label: "Drafts", icon: FileText }, { id: "archive", label: "Archive", icon: Archive }, { id: "trash", label: "Trash", icon: Trash2 }];

  const loadAccounts = useCallback(async () => {
    try { const result = await request("/api/mail/accounts"); setAccounts(z.object({ accounts: z.array(mailAccountSchema) }).parse(result).accounts); } catch { setAccounts([]); }
  }, []);
  useEffect(() => { void loadAccounts(); }, [loadAccounts]);
  const load = useCallback(async (more = false) => {
    setLoading(true);
    try {
      if (account === "local") {
        const value = await request(`/api/review${folder === "all" ? "" : `?folder=${encodeURIComponent(folder)}`}`) as { items?: ReviewItem[]; counts?: Record<string, number> };
        const items = Array.isArray(value.items) ? value.items : [];
        setReviews(items);
        setMessages(items.map((item) => ({ id: item.id, subject: item.subject, from: item.from, body: item.body, preview: item.body, to: [], folder: item.folder, received_at: item.created_at, unread: false, starred: false, attachments: item.attachments ?? [] })));
        setCounts(value.counts ?? {}); setCursor(null);
      } else {
        const params = new URLSearchParams({ account_id: account, folder });
        if (more && cursor) params.set("cursor", cursor);
        const page = mailPageSchema.parse(await request(`/api/mail/messages?${params}`));
        setMessages((previous) => more ? [...previous, ...page.messages.filter((item) => !previous.some((existing) => existing.id === item.id))] : page.messages);
        setCounts(page.counts); setCursor(page.next_cursor); setReviews([]);
      }
      setError("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Inbox is unavailable."); }
    finally { setLoading(false); }
  }, [account, folder, cursor]);
  useEffect(() => {
    setSelected(null); setMobileReading(false); setMessages([]); setQuery("");
    void load();
    const timer = window.setInterval(() => void load(), account === "local" ? 8000 : 30000);
    return () => window.clearInterval(timer);
  // Cursor changes must not reset the message list or restart pagination.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [account, folder]);
  const visible = messages.filter((message) => `${message.subject} ${message.from} ${message.preview} ${message.body}`.toLowerCase().includes(query.toLowerCase()));

  const action = async (op: string) => {
    if (!current) return;
    setBusy(true);
    try {
      if (local) await request("/api/review/action", op === "delete" ? { op: "delete", id: current.id } : { op: "decide", id: current.id, decision: op, note });
      else await request("/api/mail/messages/action", { schema_version: 1, account_id: account, message_id: current.id, op });
      await load();
      if (["delete", "archive"].includes(op)) { setSelected(null); setMobileReading(false); }
    } catch (reason) { toast.error(reason instanceof Error ? reason.message : "Mail action failed."); }
    finally { setBusy(false); }
  };
  const openMessage = (message: MailMessage) => {
    setSelected(message.id); setMobileReading(true); setNote(reviews.find((item) => item.id === message.id)?.decision_note ?? "");
  };
  const downloadAttachment = async (attachment: MailMessage["attachments"][number]) => {
    if (!current || local) return;
    try {
      const { data, error } = await supabase.auth.getSession();
      if (error) throw error;
      if (!data.session) throw new Error("Sign in to download this attachment.");
      const response = await fetch(`${API}/api/mail/messages/${encodeURIComponent(current.id)}/attachments/${encodeURIComponent(attachment.id)}?account_id=${encodeURIComponent(account)}`, { headers: { Authorization: `Bearer ${data.session.access_token}` } });
      if (!response.ok) throw new Error("This attachment could not be downloaded from your mail service.");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a"); link.href = url; link.download = attachment.name; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { toast.error(reason instanceof Error ? reason.message : "Attachment download failed."); }
  };
  const connect = async () => {
    setBusy(true); setConnectError("");
    try {
      const result = await request("/api/mail/connect", { schema_version: 1, provider, return_url: `${window.location.origin}/?tab=Inbox` });
      if (typeof result.authorize_url !== "string") throw new Error(provider === "imap" ? "Configure your mail server in the backend before connecting this account." : "The mail service did not return a sign-in address.");
      window.location.assign(mailAuthorizationUrl(result.authorize_url, provider));
    } catch (reason) { setConnectError(reason instanceof Error ? reason.message : "Could not connect mail."); }
    finally { setBusy(false); }
  };
  const compose = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true);
    try {
      if (local) await request("/api/review/items", { subject: draft.subject, from: draft.from, body: draft.body });
      else {
        const fingerprint = JSON.stringify({ account, ...draft });
        if (sendReceipt.current?.fingerprint !== fingerprint) sendReceipt.current = { fingerprint, key: crypto.randomUUID() };
        const payload = mailSendSchema.parse({ schema_version: 1, account_id: account, to: draft.to.split(/[,;]/).map((value) => value.trim()).filter(Boolean), subject: draft.subject, body: draft.body, ...(draft.replyId ? { reply_to_id: draft.replyId } : {}), idempotency_key: sendReceipt.current.key });
        const result = await request("/api/mail/send", payload);
        if (!["sent", "queued"].includes(result.status)) throw new Error("The mail service has not confirmed this message.");
        toast.success(result.status === "sent" ? "Message sent" : "Message queued by your mail service");
      }
      setComposeOpen(false); sendReceipt.current = null; setDraft({ to: "", from: "local chat", subject: "", body: "", replyId: "" }); await load();
    } catch (reason) { toast.error(reason instanceof z.ZodError ? "Enter a valid recipient and subject." : reason instanceof Error ? reason.message : "Could not send this message."); }
    finally { setBusy(false); }
  };

  return <section className="@container flex min-h-[620px] min-w-0 flex-1 flex-col overflow-hidden bg-background" aria-label="Mail inbox">
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-5">
      <div><div className="flex items-center gap-2 text-muted-foreground"><Mail className="h-4 w-4" /><span className="font-mono text-[10px] uppercase">Hivedeck Mail</span></div><h1 className="mt-1 text-3xl font-semibold">Inbox</h1><p className="mt-1 text-xs text-muted-foreground">{local ? "Local review" : activeAccount?.address} · {messages.length} messages</p></div>
      <div className="flex gap-1"><Button variant="ghost" size="icon" className="h-11 w-11" aria-label="Refresh inbox" title="Refresh inbox" disabled={loading} onClick={() => { void loadAccounts(); void load(); }}><RefreshCw className={loading ? "animate-spin" : ""} /></Button><Button variant="ghost" size="icon" className="h-11 w-11" aria-label="Connect mail account" title="Connect mail account" onClick={() => { setConnectOpen(true); setConnectError(""); }}><Link2 /></Button><Button variant="secondary" size="icon" className="h-11 w-11" aria-label={local ? "Add email copy" : "Compose email"} title={local ? "Add email copy" : "Compose email"} onClick={() => { setDraft({ to: "", from: "local chat", subject: "", body: "", replyId: "" }); setComposeOpen(true); }}><Pencil /></Button></div>
    </header>
    {error && <div role="alert" className="flex items-center gap-2 border-b border-border py-3 text-xs text-muted-foreground"><Mail className="h-4 w-4 shrink-0" />{error}<Button variant="ghost" size="icon" className="ml-auto h-11 w-11" aria-label="Retry inbox" onClick={() => void load()}><RefreshCw /></Button></div>}
    <div className="grid min-h-0 flex-1 content-start grid-cols-1 @2xl:content-stretch @4xl:grid-cols-[170px_290px_minmax(0,1fr)] @2xl:grid-cols-[260px_minmax(0,1fr)]">
      <nav aria-label="Mailboxes" className="border-b border-border bg-card/50 p-3 @2xl:col-span-2 @4xl:col-span-1 @4xl:border-b-0 @4xl:border-r">
        <Select value={account} onValueChange={(value) => { setAccount(value); setFolder("inbox"); }}><SelectTrigger aria-label="Mail account" className="h-11"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="local">Local review</SelectItem>{accounts.map((item) => <SelectItem key={item.id} value={item.id}>{item.address}</SelectItem>)}</SelectContent></Select>
        <div className="no-scrollbar mt-3 flex gap-1 overflow-x-auto @4xl:flex-col">{folders.map(({ id, label, icon: Icon }) => <Button key={id} variant={folder === id ? "secondary" : "ghost"} className="h-11 shrink-0 justify-start px-3 text-xs" aria-pressed={folder === id} onClick={() => setFolder(id)}><Icon /><span>{label}</span>{counts[id] ? <span className="ml-auto font-mono text-[10px] text-muted-foreground">{counts[id]}</span> : null}</Button>)}</div>
        <Button variant="ghost" className="mt-3 hidden h-11 w-full justify-start text-xs @4xl:flex" onClick={() => setConnectOpen(true)}><Plus />Add account</Button>
      </nav>
      <div className={cn("flex min-h-0 min-w-0 flex-col border-border @2xl:border-r", mobileReading && "hidden @2xl:flex")}>
        <div className="border-b border-border p-3"><label className="flex h-11 items-center gap-2 rounded-md bg-muted px-3"><Search className="h-4 w-4 shrink-0 text-muted-foreground" /><input aria-label="Search mail" placeholder="Search mail" className="min-w-0 flex-1 bg-transparent text-sm outline-none" value={query} onChange={(event) => setQuery(event.target.value)} />{query && <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Clear mail search" onClick={() => setQuery("")}><X /></Button>}</label></div>
        <div className="max-h-[560px] min-h-0 flex-1 overflow-auto">{visible.map((message) => <Button key={message.id} variant="ghost" className={cn("h-auto min-h-28 w-full flex-col items-stretch gap-1 rounded-none border-b border-border px-4 py-4 text-left whitespace-normal", selected === message.id && "bg-secondary")} onClick={() => openMessage(message)}>
          <span className="flex min-w-0 items-center gap-2"><span className={cn("min-w-0 flex-1 truncate text-sm", message.unread ? "font-semibold" : "font-medium")}>{message.from}</span><time className="shrink-0 text-[10px] text-muted-foreground">{dateLabel(message.received_at)}</time></span>
          <span className="flex min-w-0 items-center gap-2"><span className="min-w-0 flex-1 truncate text-xs font-medium">{message.subject || "(No subject)"}</span>{message.unread && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-foreground" />}{message.starred && <Star className="h-3 w-3" />}{message.attachments.length > 0 && <Paperclip className="h-3 w-3" />}</span><span className="line-clamp-2 text-xs leading-5 text-muted-foreground">{message.preview || message.body || "No preview"}</span>
        </Button>)}
          {!visible.length && <div className="flex min-h-64 flex-col items-center justify-center gap-3 p-6 text-center text-muted-foreground">{loading ? <LoaderCircle className="h-6 w-6 animate-spin" /> : <Inbox className="h-8 w-8" />}<p className="text-sm">{loading ? "Loading messages…" : query ? "No matching messages" : "You're all caught up"}</p>{!accounts.length && !query && <Button variant="outline" className="h-11 text-xs" onClick={() => setConnectOpen(true)}><Link2 />Connect a mail account</Button>}</div>}
          {cursor && <Button variant="ghost" className="h-11 w-full" disabled={loading} onClick={() => void load(true)}>Load more</Button>}
        </div>
      </div>
      <article className={cn("min-w-0 bg-background", !mobileReading && "hidden @2xl:block")} aria-label="Message reader">
        {!current ? <div className="flex h-full min-h-80 flex-col items-center justify-center gap-3 text-muted-foreground"><MailOpen className="h-10 w-10 stroke-1" /><p className="text-sm">No message selected</p></div> : <>
          <div className="flex flex-wrap items-center gap-1 border-b border-border px-4 py-2"><Button variant="ghost" size="icon" className="h-11 w-11 @2xl:hidden" aria-label="Back to messages" onClick={() => setMobileReading(false)}><ArrowLeft /></Button>
            {!local && <><Button variant="ghost" size="icon" className="h-11 w-11" title="Archive message" aria-label="Archive message" disabled={busy} onClick={() => void action("archive")}><Archive /></Button><Button variant="ghost" size="icon" className="h-11 w-11" title={current.unread ? "Mark as read" : "Mark as unread"} aria-label={current.unread ? "Mark as read" : "Mark as unread"} disabled={busy} onClick={() => void action(current.unread ? "read" : "unread")}><MailOpen /></Button><Button variant={current.starred ? "secondary" : "ghost"} size="icon" className="h-11 w-11" title="Star message" aria-label="Star message" disabled={busy} onClick={() => void action(current.starred ? "unstar" : "star")}><Star /></Button></>}
            <Button variant="ghost" size="icon" className="h-11 w-11" title="Delete message" aria-label="Delete message" disabled={busy} onClick={() => void action("delete")}><Trash2 /></Button>
            {!local && <Button variant="ghost" size="icon" className="ml-auto h-11 w-11" title="Reply" aria-label="Reply" onClick={() => { setDraft({ to: current.from.match(/<([^>]+)>/)?.[1] ?? current.from, from: "", subject: /^re:/i.test(current.subject) ? current.subject : `Re: ${current.subject}`, body: "", replyId: current.id }); setComposeOpen(true); }}><Reply /></Button>}
          </div>
          <div className="max-h-[620px] overflow-auto px-5 py-6 @4xl:px-7"><h2 className="break-words text-xl font-semibold leading-7">{current.subject}</h2><div className="mt-5 flex items-start gap-3 border-b border-border pb-5"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-md bg-secondary text-sm font-semibold">{current.from.slice(0, 2).toUpperCase()}</span><div className="min-w-0 flex-1"><p className="break-words text-sm font-medium">{current.from}</p><p className="mt-1 break-words text-xs text-muted-foreground">{current.to.length ? `To: ${current.to.join(", ")}` : "Local review"}</p><time className="mt-1 block text-[11px] text-muted-foreground">{new Date(current.received_at).toLocaleString()}</time></div></div>
            <div className="mt-6 whitespace-pre-wrap break-words text-sm leading-7">{current.body || current.preview || "No message body."}</div>
            {current.attachments.length > 0 && <div className="mt-6 border-t border-border pt-4">{current.attachments.map((attachment) => <div key={attachment.id} className="flex items-center gap-2 py-2 text-xs"><Paperclip className="h-4 w-4 shrink-0" />{local ? <a className="min-w-0 flex-1 truncate underline" href={`${API}/api/review/${encodeURIComponent(current.id)}/files/${encodeURIComponent(attachment.name)}`}>{attachment.name}</a> : <Button variant="link" className="h-11 min-w-0 flex-1 justify-start px-0 text-xs" onClick={() => void downloadAttachment(attachment)}><span className="truncate">{attachment.name}</span></Button>}<span className="text-muted-foreground">{Math.max(1, Math.round(attachment.size / 1024))} KB</span></div>)}</div>}
            {local && <div className="mt-8 border-t border-border pt-5"><p className="text-xs font-medium">{currentReview?.decision === "approved" ? "Approved" : currentReview?.decision === "changes" ? "Changes requested" : "Review decision"}</p><textarea aria-label="Review note" className="mt-3 w-full rounded-md border border-border bg-card p-3 text-sm outline-none" rows={3} value={note} onChange={(event) => setNote(event.target.value)} placeholder="Note to the sending chat" /><div className="mt-3 flex flex-wrap gap-2"><Button variant="outline" className="h-11" disabled={busy} onClick={() => void action("changes")}><Reply />Needs changes</Button><Button className="h-11" disabled={busy} onClick={() => void action("approved")}><Check />Approve</Button></div></div>}
          </div>
        </>}
      </article>
    </div>
    <Dialog open={connectOpen} onOpenChange={setConnectOpen}><DialogContent className="max-w-md"><DialogHeader><DialogTitle>Connect mail account</DialogTitle><DialogDescription>Authorize your mail service. Passwords and mail-service tokens stay in your backend.</DialogDescription></DialogHeader><div className="grid grid-cols-3 gap-2">{[{ id: "gmail", name: "Gmail" }, { id: "outlook", name: "Outlook" }, { id: "imap", name: "Other / IMAP" }].map((item) => <Button key={item.id} variant={provider === item.id ? "secondary" : "outline"} className="h-16 flex-col gap-1 text-xs" aria-pressed={provider === item.id} onClick={() => { setProvider(item.id); setConnectError(""); }}><Mail />{item.name}</Button>)}</div>{connectError && <p role="alert" className="text-sm text-muted-foreground">{connectError}</p>}<Button className="h-11" disabled={busy} onClick={() => void connect()}>{busy ? <LoaderCircle className="animate-spin" /> : <Link2 />}Continue with {provider === "imap" ? "mail server" : provider === "gmail" ? "Gmail" : "Outlook"}</Button></DialogContent></Dialog>
    <Dialog open={composeOpen} onOpenChange={setComposeOpen}><DialogContent className="max-w-2xl"><DialogHeader><DialogTitle>{local ? "Add email copy" : "New message"}</DialogTitle><DialogDescription>{local ? "Save a message to the local review inbox. This does not send email." : activeAccount?.address}</DialogDescription></DialogHeader><form onSubmit={(event) => void compose(event)} className="space-y-3">{local ? <input aria-label="From" className={field} value={draft.from} onChange={(event) => setDraft({ ...draft, from: event.target.value })} placeholder="From" /> : <input aria-label="To" className={field} value={draft.to} onChange={(event) => setDraft({ ...draft, to: event.target.value })} placeholder="To" required />}<input aria-label="Subject" className={field} value={draft.subject} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} placeholder="Subject" required /><textarea aria-label="Message body" className="min-h-52 w-full resize-y rounded-md border border-input bg-background p-3 text-sm outline-none" value={draft.body} onChange={(event) => setDraft({ ...draft, body: event.target.value })} placeholder="Message" /><div className="flex justify-end gap-2"><Button type="button" variant="ghost" className="h-11" onClick={() => setComposeOpen(false)}>Cancel</Button><Button type="submit" className="h-11" disabled={busy || !draft.subject.trim() || (!local && !draft.to.trim())}>{busy ? <LoaderCircle className="animate-spin" /> : local ? <Plus /> : <Send />}{local ? "Add to inbox" : "Send"}</Button></div></form></DialogContent></Dialog>
  </section>;
}