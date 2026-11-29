import { describe, expect, it } from "vitest";
import { mailAuthorizationUrl, mailSendSchema, mailPageSchema } from "./mail";
describe("provider-neutral mail contract", () => {
  it("accepts canonical inbox messages from any provider", () => {
    const page = mailPageSchema.parse({ messages: [{ id: "mail-1", subject: "Report", from: "team@example.com", received_at: "2026-11-29T04:00:00Z", folder: "inbox" }] });
    expect(page.messages[0]?.id).toBe("mail-1");
    expect(page.next_cursor).toBeNull();
  });
  it("requires a valid recipient and account before sending", () => {
    expect(mailSendSchema.safeParse({ schema_version: 1, account_id: "", to: ["not-email"], subject: "Hello", body: "Hi", idempotency_key: "12345678-1234-4123-8123-123456789012" }).success).toBe(false);
  });
  it("allows only the selected provider's secure authorization host", () => {
    expect(mailAuthorizationUrl("https://accounts.google.com/o/oauth2/v2/auth", "gmail")).toBe("https://accounts.google.com/o/oauth2/v2/auth");
    expect(() => mailAuthorizationUrl("https://accounts.google.com.evil.example/auth", "gmail")).toThrow();
    expect(() => mailAuthorizationUrl("http://accounts.google.com/auth", "gmail")).toThrow();
  });
});