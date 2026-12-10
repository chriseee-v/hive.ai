// The agent roster. Client-safe: names, roles and colours only; prompts live in agents.server.ts.
export interface Agent {
  id: string;
  name: string;
  role: string;
  /** Body colour from the mascot sheet. */
  color: string;
  /** Accent colour (beaks, hats, mouths) from the mascot sheet. */
  accent: string;
  tagline: string;
  /** Status words shown while this agent is working. */
  labels: [string, string, string, string];
  suggestions: [string, string, string];
}

export const AGENTS: Agent[] = [
  {
    id: "coder",
    name: "Coder",
    role: "builds",
    color: "#c9bfff",
    accent: "#8fe6a0",
    tagline: "Writes and explains code, step by step.",
    labels: ["Thinking", "Sketching", "Building", "Compiling"],
    suggestions: [
      "Write a function that removes duplicates from a list",
      "Explain what an API is with a small example",
      "Turn this idea into a step-by-step build plan",
    ],
  },
  {
    id: "scout",
    name: "Scout",
    role: "research",
    color: "#ffc2e8",
    accent: "#ffd966",
    tagline: "Digs into a topic and reports back clearly.",
    labels: ["Thinking", "Searching", "Comparing", "Summarizing"],
    suggestions: [
      "Compare electric and hybrid cars for city driving",
      "Give me a quick briefing on how solar panels work",
      "What should I know before adopting a rescue dog?",
    ],
  },
  {
    id: "watch",
    name: "Watch",
    role: "monitor",
    color: "#bff5dc",
    accent: "#ff9fd0",
    tagline: "Helps you decide what to track and when to worry.",
    labels: ["Thinking", "Scanning", "Checking", "Reporting"],
    suggestions: [
      "What should a small online shop keep an eye on each week?",
      "Design a simple health check for a website",
      "Which numbers tell me my newsletter is working?",
    ],
  },
  {
    id: "quill",
    name: "Quill",
    role: "writer",
    color: "#ffd0a8",
    accent: "#9fd0f5",
    tagline: "Drafts, edits and polishes your words.",
    labels: ["Thinking", "Outlining", "Drafting", "Polishing"],
    suggestions: [
      "Write a warm welcome email for new customers",
      "Tighten this paragraph without losing the meaning",
      "Give me five headline ideas for a bakery opening",
    ],
  },
  {
    id: "octo",
    name: "Octo",
    role: "orchestrate",
    color: "#bfe0ff",
    accent: "#ffd966",
    tagline: "Breaks big goals into tasks for the crew.",
    labels: ["Thinking", "Planning", "Delegating", "Assembling"],
    suggestions: [
      "Plan a product launch and say which agent handles each part",
      "Break 'start a podcast' into a two-week plan",
      "Organise my week around three big priorities",
    ],
  },
  {
    id: "aegis",
    name: "Aegis",
    role: "security",
    color: "#fff0a0",
    accent: "#c9bfff",
    tagline: "Spots risks and tells you how to close them.",
    labels: ["Thinking", "Inspecting", "Probing", "Hardening"],
    suggestions: [
      "How do I make my passwords safer without losing my mind?",
      "Review the risks of a public sign-up form",
      "Is this email a scam? Tell me what to look for",
    ],
  },
  {
    id: "pixel",
    name: "Pixel",
    role: "design",
    color: "#ffb3c7",
    accent: "#c9bfff",
    tagline: "Gives sharp advice on look, layout and feel.",
    labels: ["Thinking", "Sketching", "Arranging", "Refining"],
    suggestions: [
      "Suggest a colour palette for a calm reading app",
      "How should I lay out a pricing page?",
      "Critique a landing page with one big photo and a headline",
    ],
  },
  {
    id: "flux",
    name: "Flux",
    role: "data",
    color: "#a8eef0",
    accent: "#ff9fd0",
    tagline: "Makes sense of numbers, tables and trends.",
    labels: ["Thinking", "Counting", "Analyzing", "Charting"],
    suggestions: [
      "Explain average, median and mode with one example",
      "How would I structure a spreadsheet for monthly spending?",
      "What chart fits sales by month across three years?",
    ],
  },
  {
    id: "spark",
    name: "Spark",
    role: "deploy",
    color: "#ffc89a",
    accent: "#ff9fd0",
    tagline: "Gets things launched with a clear checklist.",
    labels: ["Thinking", "Packing", "Fueling", "Launching"],
    suggestions: [
      "Give me a launch-day checklist for a new website",
      "What should I test before going live?",
      "How do I roll back safely if a release goes wrong?",
    ],
  },
  {
    id: "nova",
    name: "Nova",
    role: "assistant",
    color: "#d4c8ff",
    accent: "#8fe6a0",
    tagline: "Your everyday helper for anything at all.",
    labels: ["Thinking", "Searching", "Analyzing", "Composing"],
    suggestions: [
      "Plan a relaxed weekend in Lisbon",
      "Explain how interest rates affect my savings",
      "Help me write a polite 'no' to a meeting invite",
    ],
  },
  {
    id: "bugsy",
    name: "Bugsy",
    role: "debug",
    color: "#c8f5a0",
    accent: "#ff9fd0",
    tagline: "Hunts down what's broken and why.",
    labels: ["Thinking", "Tracing", "Isolating", "Patching"],
    suggestions: [
      "My page is blank after an update. Where do I start?",
      "Explain this error: 'undefined is not a function'",
      "Teach me a calm routine for finding any bug",
    ],
  },
  {
    id: "sage",
    name: "Sage",
    role: "memory",
    color: "#e0d0ff",
    accent: "#ffd966",
    tagline: "Recalls and sums up what was said in this chat.",
    labels: ["Thinking", "Recalling", "Connecting", "Distilling"],
    suggestions: [
      "Summarise this chat so far in five bullet points",
      "Turn our decisions into a short list I can save",
      "What questions are still open in this conversation?",
    ],
  },
];

export const DEFAULT_AGENT_ID = "nova";

export function getAgent(id: string | undefined): Agent {
  const found = AGENTS.find((a) => a.id === id) ?? AGENTS.find((a) => a.id === DEFAULT_AGENT_ID);
  if (!found) throw new Error("Agent roster is empty");
  return found;
}

export function hexToRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.replace("#", ""), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
