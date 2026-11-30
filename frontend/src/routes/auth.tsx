import { createFileRoute, useNavigate } from "@tanstack/react-router";
import AuthSectionOne from "@/components/ui/auth-section-1";

export const Route = createFileRoute("/auth")({
  head: () => ({ meta: [{ title: "Sign in · Hivedeck" }, { name: "description", content: "Sign in to Hivedeck to keep your Command Centre chats." },
    { property: "og:title", content: "Sign in · Hivedeck" }, { property: "og:description", content: "Sign in to Hivedeck." }, { property: "og:type", content: "website" }, { name: "twitter:card", content: "summary" }] }),
  component: AuthPage,
});

function AuthPage() {
  const navigate = useNavigate();
  return <AuthSectionOne onSignedIn={() => void navigate({ to: "/", search: { tab: "Chat" } })} />;
}
