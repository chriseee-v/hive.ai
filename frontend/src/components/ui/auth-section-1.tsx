"use client";

import { GrainGradient } from "@paper-design/shaders-react";
import { SignIn } from "@clerk/tanstack-react-start";

type AuthSectionOneProps = {
  /** Which form to show first. Kept for caller compatibility; Clerk handles both. */
  mode?: "signin" | "signup";
  /** Where to go after a successful sign-in. */
  redirectTo?: string;
  /** Optional callback instead of navigating. */
  onSignedIn?: () => void;
  /** Optional email-bound access invite carried through the flow. */
  inviteToken?: string;
};

/**
 * Account entry surface for /auth and /demo, with the original animated
 * background. Clerk is the single identity provider, so the form itself is
 * Clerk's prebuilt component.
 */
export default function AuthSectionOne(_props: AuthSectionOneProps) {
  return (
    <div className="relative flex min-h-screen overflow-hidden bg-black p-6 text-white sm:p-10">
      <GrainGradient
        speed={1}
        scale={1}
        rotation={0}
        offsetX={0}
        offsetY={0}
        softness={0.5}
        intensity={0.5}
        noise={0.25}
        shape="corners"
        frame={2854.5}
        colors={["#FFFFFF", "#FC7819", "#FC7819", "#FFFFFF"]}
        colorBack="#00000000"
        className="absolute inset-0 bg-black"
      />
      {/* Scrim: the shader's bright orange/white areas would otherwise wash out
          the white copy. */}
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-black/70 via-black/30 to-black/50" />

      <div className="relative z-10 mx-auto flex w-full max-w-6xl flex-col gap-10 py-4 lg:flex-row lg:items-center lg:justify-between lg:gap-16">
        <div className="flex flex-col gap-6 lg:flex-1">
          <h2 className="max-w-[620px] text-5xl font-medium tracking-[-0.05em] text-white sm:text-6xl lg:text-[64px] lg:leading-[0.98] xl:text-[70px]">
            Think fast,
            <br />
            Build faster
          </h2>
          <p className="max-w-sm text-sm text-white/90 drop-shadow-[0_1px_3px_rgba(0,0,0,0.9)]">
            Your command centre for machines, agents and automations.
          </p>
        </div>

        <div className="flex w-full items-center justify-center lg:w-[440px] lg:shrink-0">
          <SignIn />
        </div>
      </div>
    </div>
  );
}
