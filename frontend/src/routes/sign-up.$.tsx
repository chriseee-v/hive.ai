import { SignUp } from "@clerk/tanstack-react-start";
import { GrainGradient } from "@paper-design/shaders-react";
import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/sign-up/$")({
  head: () => ({ meta: [{ title: "Create account · Hivedeck" }] }),
  component: Page,
});

function Page() {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-black p-6 text-white">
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
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-black/70 via-black/30 to-black/50" />
      <div className="relative z-10 w-full max-w-md">
        <SignUp />
      </div>
    </div>
  );
}
