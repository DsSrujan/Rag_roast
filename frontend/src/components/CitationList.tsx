import { ExternalLink, FileCode2 } from "lucide-react";
import type { Citation } from "../types/api";

interface CitationListProps {
  citations: Citation[];
}

export function CitationList({ citations }: CitationListProps) {
  if (citations.length === 0) return null;

  return (
    <div className="mt-3 border-t border-hairline pt-2.5">
      <p className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-ink-muted">
        Verified GitHub Citations ({citations.length})
      </p>
      <div className="flex flex-wrap gap-1.5">
        {citations.map((cite) => (
          <a
            key={`${cite.file_path}:${cite.start_line}-${cite.end_line}`}
            href={cite.url}
            target="_blank"
            rel="noreferrer"
            className="group inline-flex items-center gap-1.5 rounded border border-hairline bg-paper px-2.5 py-1 font-mono text-[11px] text-ink transition-colors hover:border-ink hover:bg-surface"
          >
            <FileCode2 className="h-3 w-3 shrink-0 text-pine" />
            <span className="font-medium">{cite.file_path}</span>
            <span className="text-ink-muted">
              L{cite.start_line}–{cite.end_line}
            </span>
            {cite.symbol && !cite.symbol.startsWith("lines_") && (
              <span className="hidden rounded bg-surface-muted px-1 text-[10px] text-ink-muted sm:inline">
                {cite.symbol}
              </span>
            )}
            <ExternalLink className="h-2.5 w-2.5 text-ink-muted transition-colors group-hover:text-rust" />
          </a>
        ))}
      </div>
    </div>
  );
}
