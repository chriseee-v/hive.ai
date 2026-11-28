export function conversationTitle(backendTitle?: string, savedTitle?: string): string {
  return backendTitle?.trim() || savedTitle?.trim() || "New conversation";
}
