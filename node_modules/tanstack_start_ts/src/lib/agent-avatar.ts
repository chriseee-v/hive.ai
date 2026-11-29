import { z } from "zod";

export const agentIconKeys = ["bot", "code", "research", "shield", "terminal", "network", "tools", "brain"] as const;
export const agentAvatarSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("icon"), icon: z.enum(agentIconKeys) }),
  z.object({ kind: z.literal("image"), url: z.string().max(400000).regex(/^data:image\/(?:webp|png|jpeg);base64,[A-Za-z0-9+/=]+$/) }),
]);
export type AgentAvatar = z.infer<typeof agentAvatarSchema>;
export function validateAgentPhoto(file: { type: string; size: number }) {
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) throw new Error("Choose a PNG, JPEG or WebP photo.");
  if (file.size > 5 * 1024 * 1024) throw new Error("Choose a photo smaller than 5 MB.");
}