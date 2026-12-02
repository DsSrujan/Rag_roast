import { ExternalLink, Skull } from "lucide-react";
import type { CursedCommit } from "../types/api";

interface CursedLeaderboardProps {
  commits: CursedCommit[];
  repoUrl: string;
}

export function CursedLeaderboard({ commits, repoUrl }: CursedLeaderboardProps) {
  return (
    <div className="rounded border border-hairline bg-surface p-5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 font-serif text-lg font-semibold text-ink">
            <Skull className="h-4 w-4 text-rust" />
            Cursed Commit Leaderboard
          </h2>
          <p className="font-mono text-[11px] text-ink-muted">
            Scored deterministically from commit timing, diff size, and message discipline
          </p>
        </div>
      </div>

      {commits.length === 0 ? (
        <p className="py-8 text-center font-mono text-xs text-ink-muted">
          Remarkably clean commit history — no cursed commits flagged.
        </p>
      ) : (
        <div className="mt-4 space-y-2.5">
          {commits.map((commit, idx) => (
            <div
              key={commit.sha}
              className="rounded border border-hairline bg-paper/60 p-3.5 transition-colors hover:border-ink/40"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span className="rounded bg-ink px-1.5 py-0.5 font-semibold text-paper">
                      #{idx + 1}
                    </span>
                    <a
                      href={`${repoUrl}/commit/${commit.sha}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-semibold text-rust hover:underline"
                    >
                      {commit.short_sha}
                      <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                    <span className="font-medium text-ink">{commit.author_name}</span>
                    <span className="text-ink-muted">
                      {commit.authored_at.slice(0, 16).replace("T", " ")}
                    </span>
                  </div>
                  <p className="mt-1.5 break-words font-mono text-xs font-medium text-ink">
                    &ldquo;{commit.message || "(empty message)"}&rdquo;
                  </p>
                </div>

                <div className="shrink-0 text-right font-mono">
                  <span className="inline-block rounded border border-rust/40 bg-rust-soft px-2 py-0.5 text-[11px] font-semibold text-rust">
                    Curse {commit.curse_score}
                  </span>
                  <p className="mt-1 text-[10px] text-ink-muted">
                    <span className="text-pine">+{commit.insertions}</span> /{" "}
                    <span className="text-rust">-{commit.deletions}</span> ·{" "}
                    {commit.files_changed}f
                  </p>
                </div>
              </div>

              <div className="mt-2 flex flex-wrap gap-1.5">
                {commit.reasons.map((reason) => (
                  <span
                    key={reason}
                    className="rounded border border-hairline bg-surface px-2 py-0.5 font-mono text-[10px] text-ink-muted"
                  >
                    {reason}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
