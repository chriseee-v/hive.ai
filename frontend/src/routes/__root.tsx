import { ClerkProvider, useAuth } from "@clerk/tanstack-react-start";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Outlet, Link, createRootRouteWithContext, HeadContent, Scripts, type ErrorComponentProps } from "@tanstack/react-router";
import { useEffect, type ReactNode } from "react";
import { Toaster } from "@/components/ui/sonner";
import { HiveProvider } from "@/components/deck/hive-provider";
import { ThemeProvider, useTheme } from "@/components/deck/theme-provider";
import { WorkspaceProvider } from "@/components/deck/workspace-provider";
import { AgentAvatarProvider } from "@/components/deck/agent-avatar-provider";
import { identityToken, registerTokenGetter } from "@/lib/identity";
import { commandCentreApi } from "@/lib/command-centre-api";
import appCss from "../styles.css?url";

function NotFoundComponent() {
  return <div className="flex min-h-screen items-center justify-center bg-background px-4"><div className="text-center"><h1 className="text-7xl font-bold">404</h1><p className="mt-3 text-muted-foreground">That Command Centre view does not exist.</p><Link className="mt-6 inline-flex bg-primary px-4 py-2 text-primary-foreground" to="/">Return home</Link></div></div>;
}

function ErrorComponent({ error }: ErrorComponentProps) {
  console.error(error);
  return <div className="flex min-h-screen items-center justify-center bg-background px-4"><div className="max-w-md text-center"><h1 className="text-xl font-semibold">This view could not load</h1><p className="mt-3 text-muted-foreground">{error instanceof Error ? error.message : "Please refresh the Command Centre."}</p></div></div>;
}

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  head: () => ({ meta: [{ charSet: "utf-8" }, { name: "viewport", content: "width=device-width, initial-scale=1" }, { title: "AI Command Centre" }, { name: "description", content: "Local-first agent command centre for Windows." }], links: [{ rel: "stylesheet", href: appCss }, { rel: "preconnect", href: "https://fonts.googleapis.com" }, { rel: "preconnect", href: "https://fonts.gstatic.com", crossOrigin: "anonymous" }, { rel: "stylesheet", href: "https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" }, { rel: "icon", href: "/favicon.ico", type: "image/x-icon" }] }),
  shellComponent: RootShell, component: RootComponent, notFoundComponent: NotFoundComponent, errorComponent: ErrorComponent,
});

function RootShell({ children }: { children: ReactNode }) {
  return <html lang="en" suppressHydrationWarning><head><HeadContent /></head><body><ClerkProvider>{children}</ClerkProvider><Scripts /></body></html>;
}

/**
 * Bridges Clerk's hook-backed token getter to the non-React helpers in
 * lib/identity, so data modules never depend on the browser singleton timing.
 */
function IdentityBridge() {
  const { isLoaded, getToken } = useAuth();
  useEffect(() => {
    if (!isLoaded) return;
    registerTokenGetter(() => getToken());
    return () => registerTokenGetter(null);
  }, [isLoaded, getToken]);
  return null;
}

/**
 * Attaches the Clerk session token to every Command Centre API request.
 * One wrapper instead of editing every fetch call site, and it never touches
 * third-party origins (Supabase, Clerk, fonts).
 */
function AuthenticatedFetch() {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const original: typeof fetch = window.fetch.bind(window);
    const api = commandCentreApi().replace(/\/+$/, "");
    const isApiUrl = (url: string) =>
      url.startsWith(`${api}/api/`) || url === `${api}/api` || url.startsWith("/api/");
    window.fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (isApiUrl(url)) {
        const token = await identityToken();
        if (token) {
          const headers = new Headers(
            init?.headers ?? (input instanceof Request ? input.headers : undefined),
          );
          if (!headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);
          if (input instanceof Request) {
            input = new Request(input, { headers });
            init = undefined;
          } else {
            init = { ...(init ?? {}), headers };
          }
        }
      }
      return original(input, init);
    };
    return () => {
      window.fetch = original;
    };
  }, []);
  return null;
}

function RootComponent() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        // Paint cached data instantly on tab switches/refresh paints while
        // revalidating in the background; views opt into faster polling.
        staleTime: 20_000,
        refetchOnWindowFocus: false,
        retry: 1,
      },
    },
  });
  return <QueryClientProvider client={queryClient}><IdentityBridge /><AuthenticatedFetch /><ThemeProvider><HiveProvider><WorkspaceProvider><AgentAvatarProvider><Outlet /></AgentAvatarProvider></WorkspaceProvider></HiveProvider><ThemeToaster /></ThemeProvider></QueryClientProvider>;
}

function ThemeToaster() {
  const { theme } = useTheme();
  return <Toaster position="top-center" theme={theme} />;
}
