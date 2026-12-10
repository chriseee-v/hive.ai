import { SignIn } from "@clerk/tanstack-react-start";

/**
 * Chat sign-in surface. Clerk is the single identity provider, so this renders
 * Clerk's prebuilt component instead of a custom password form.
 */
export function AuthForm(_props: { onSignedIn?: () => void }) {
  return (
    <div className="flex min-h-full w-full flex-1 items-start justify-center p-4 text-foreground">
      <div className="my-auto w-full max-w-md">
        <SignIn />
      </div>
    </div>
  );
}
