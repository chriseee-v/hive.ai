import * as React from "react";

import { cn } from "@/lib/utils";

/** Minimal, safe Markdown renderer (no raw HTML injection).
 *
 * Supports: headings, paragraphs, bold/italic/inline code/links, bullet and
 * numbered lists, fenced code blocks, GFM pipe tables, blockquotes and rules.
 */

/** Local .html artifact paths can't be opened from the browser (they live
 * on the server). Render them as a preview button; the deck listens for
 * this event and opens the file in its Browser tab. */
function HtmlFileButton({ path, label }: { path: string; label?: string }) {
  return (
    <button
      type="button"
      className="text-primary underline underline-offset-2 hover:text-foreground"
      title={`Preview ${path} in the deck Browser`}
      onClick={(e) => {
        e.preventDefault();
        window.dispatchEvent(new CustomEvent("hivedeck:preview-html", { detail: { path } }));
      }}
    >
      {label || path}
    </button>
  );
}

function inline(text: string, keyPrefix = ""): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|`[^`]+`|\[[^\]]+\]\((https?:\/\/[^)\s]+|\/[^\s)]+?\.html?)\)|(?<![\w/:.\-])(\/[A-Za-z0-9._\-/@]+\.html?)\b)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${i++}`;
    if (token.startsWith("**") || token.startsWith("__")) out.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`")) out.push(<code key={key} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.9em]">{token.slice(1, -1)}</code>);
    else if (token.startsWith("[")) {
      const label = token.slice(1, token.indexOf("]"));
      const href = match[2] || "";
      if (href.startsWith("/") && /\.html?$/i.test(href)) out.push(<HtmlFileButton key={key} path={href} label={label} />);
      else out.push(<a key={key} href={href} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-2">{label}</a>);
    } else if (token.startsWith("/")) out.push(<HtmlFileButton key={key} path={token} />);
    else out.push(<em key={key}>{token.slice(1, -1)}</em>);
    last = match.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function splitRow(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

function isTableSep(line: string): boolean {
  return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(line);
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i] ?? "";

    if (/^\s*$/.test(line)) { i++; continue; }

    // Fenced code
    const fence = line.match(/^\s*```(\w*)/);
    if (fence) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i] ?? "")) code.push(lines[i++] ?? "");
      i++;
      blocks.push(
        <pre key={key++} className="overflow-auto rounded-md border border-border bg-background/70 p-2 font-mono text-[10px] leading-4">
          <code>{code.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    // Table
    if (line.includes("|") && isTableSep(lines[i + 1] ?? "")) {
      const header = splitRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && (lines[i] ?? "").includes("|") && !/^\s*$/.test(lines[i] ?? "")) rows.push(splitRow(lines[i++] ?? ""));
      blocks.push(
        <div key={key++} className="overflow-auto rounded-md border border-border">
          <table className="w-full border-collapse text-left text-[11px]">
            <thead className="bg-muted/40">
              <tr>{header.map((h, c) => <th key={c} className="border-b border-border px-3 py-2 font-mono text-[9px] uppercase tracking-wider text-muted-foreground">{inline(h, `h${c}`)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, rk) => (
                <tr key={rk} className="even:bg-muted/10">
                  {r.map((cell, c) => <td key={c} className="border-b border-border/50 px-3 py-1.5 align-top">{inline(cell, `r${rk}c${c}`)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    // Heading
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading && heading[1]) {
      const level = heading[1].length;
      const cls = level === 1 ? "text-sm font-semibold" : level === 2 ? "text-xs font-semibold" : "text-[11px] font-semibold";
      blocks.push(<div key={key++} className={cn("mt-2 first:mt-0", cls)}>{inline(heading[2] ?? "", "h")}</div>);
      i++;
      continue;
    }

    // Horizontal rule
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { blocks.push(<hr key={key++} className="border-border" />); i++; continue; }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i] ?? "")) quote.push((lines[i++] ?? "").replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={key++} className="border-l-2 border-border pl-3 text-muted-foreground">{inline(quote.join(" "), "q")}</blockquote>);
      continue;
    }

    // Lists (bullet or numbered)
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i] ?? "")) items.push((lines[i++] ?? "").replace(/^\s*([-*]|\d+\.)\s+/, ""));
      blocks.push(
        ordered
          ? <ol key={key++} className="list-decimal space-y-1 pl-5 text-xs">{items.map((it, n) => <li key={n}>{inline(it, `li${n}`)}</li>)}</ol>
          : <ul key={key++} className="list-disc space-y-1 pl-5 text-xs">{items.map((it, n) => <li key={n}>{inline(it, `li${n}`)}</li>)}</ul>,
      );
      continue;
    }

    // Paragraph
    const paragraph: string[] = [];
    while (i < lines.length && !/^\s*$/.test(lines[i] ?? "") && !/^\s*(```|#{1,4}\s|[-*]\s|\d+\.\s|>)/.test(lines[i] ?? "")) paragraph.push(lines[i++] ?? "");
    if (!paragraph.length) paragraph.push(lines[i++] ?? "");
    blocks.push(<p key={key++} className="text-xs leading-relaxed">{inline(paragraph.join(" "), "p")}</p>);
  }

  return <div className={cn("space-y-2", className)}>{blocks}</div>;
}
