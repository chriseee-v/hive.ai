import { z } from "zod";

export const mailAccountSchema = z.object({ id: z.string().min(1), address: z.string(), name: z.string().optional(), provider: z.string(), status: z.enum(["connected", "syncing", "error", "disconnected"]), error: z.string().optional() });
export const mailMessageSchema = z.object({
  id: z.string().min(1), subject: z.string(), from: z.string(), to: z.array(z.string()).default([]),
  body: z.string().default(""), preview: z.string().default(""), received_at: z.string(),
  folder: z.string(), unread: z.boolean().default(false), starred: z.boolean().default(false),
  attachments: z.array(z.object({ id: z.string(), name: z.string(), size: z.number().nonnegative() })).default([]),
});
export const mailPageSchema = z.object({ messages: z.array(mailMessageSchema), counts: z.record(z.number()).default({}), next_cursor: z.string().nullable().default(null) });
export type MailAccount = z.infer<typeof mailAccountSchema>;
export type MailMessage = z.infer<typeof mailMessageSchema>;
export const mailSendSchema = z.object({ schema_version: z.literal(1), account_id: z.string().min(1), to: z.array(z.string().email()).min(1), subject: z.string().trim().min(1).max(998), body: z.string().max(100000), reply_to_id: z.string().optional(), idempotency_key: z.string().uuid() });
export function mailAuthorizationUrl(value: string, provider: string): string {
  const url = new URL(value);
  const hosts = provider === "gmail" ? ["accounts.google.com"] : provider === "outlook" ? ["login.microsoftonline.com", "login.live.com"] : [];
  if (url.protocol !== "https:" || !hosts.includes(url.hostname) || url.username || url.password) throw new Error("The mail service returned an untrusted sign-in address.");
  return url.href;
}