import { createFileRoute } from "@tanstack/react-router";
import AuthSectionOne from "@/components/ui/auth-section-1";

export const Route = createFileRoute("/demo")({
  component: Default,
});

export default function Default() {
  return <AuthSectionOne />;
}
