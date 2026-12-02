import { CheckCircle2, Loader2, Terminal } from "lucide-react";
import type { ToolCallEvent } from "../types/api";

interface ToolTraceListProps {
  toolCalls: ToolCallEvent[];
}

function formatArgs(args: Record<string, unknown>): string {
  const entries = Object.entries(args).filter(
    ([, val]) => val !== undefined && val !== null && val !== ""
  );
  if (entries.length === 0) return "";
  return entries
    .map(([key, val]) => `${key}=${typeof val === "string" ? `"${val}"` : String(val)}`)
    .join(", ");
}

export function ToolTraceList({ toolCalls }: ToolTraceListProps) {
  if (toolCalls.length === 0) return null;

  return (
    <div className="mb-3 flex flex-wrap gap-1.5">
      {toolCalls.map((tc, index) => {
        const argSummary = formatArgs(tc.arguments);
        const running = tc.status === "running";
        return (
          <div
            key={`${tc.step}-${tc.tool}-${index}`}
            className={`inline-flex max-w-full items-center gap-1.5 rounded border px-2 py-1 font-mono text-[11px] transition-colors ${
              running
                ? "border-ink/40 bg-paper text-ink"
                : "border-pine/30 bg-pine-soft/70 text-pine"
            }`}
          >
            {running ? (
              <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
            ) : (
              <CheckCircle2 className="h-3 w-3 shrink-0" />
            )}
            <Terminal className="h-3 w-3 shrink-0 opacity-60" />
            <span className="font-medium">{tc.tool}</span>
            {argSummary && (
              <span className="truncate text-[10px] opacity-80">({argSummary})</span>
            )}
          </div>
        );
      })}
    </div>
  );
}
