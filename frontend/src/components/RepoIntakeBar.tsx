import { ArrowRight, FolderGit2, Loader2, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import type { RepoSummary } from "../types/api";

interface RepoIntakeBarProps {
  repos: RepoSummary[];
  selectedRepoId: number | null;
  ingesting: boolean;
  error: string | null;
  onSelectRepo: (repoId: number) => void;
  onIngestRepo: (url: string) => Promise<void>;
  onDeleteRepo: (repoId: number) => Promise<void>;
}

const GITHUB_URL_RE = /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/?$/;

export function RepoIntakeBar({
  repos,
  selectedRepoId,
  ingesting,
  error,
  onSelectRepo,
  onIngestRepo,
  onDeleteRepo,
}: RepoIntakeBarProps) {
  const [urlInput, setUrlInput] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = urlInput.trim();
    if (!GITHUB_URL_RE.test(trimmed)) {
      setLocalError("Enter a canonical public URL: https://github.com/OWNER/REPO");
      return;
    }
    setLocalError(null);
    await onIngestRepo(trimmed);
    setUrlInput("");
  };

  const displayError = localError ?? error;

  return (
    <section className="border-b border-hairline bg-paper">
      <div className="mx-auto max-w-7xl px-5 py-4">
        <form onSubmit={handleSubmit} className="flex flex-col gap-2.5 sm:flex-row">
          <div className="relative flex-1">
            <input
              type="url"
              value={urlInput}
              onChange={(e) => {
                setUrlInput(e.target.value);
                if (localError) setLocalError(null);
              }}
              placeholder="https://github.com/OWNER/REPO"
              disabled={ingesting}
              className="w-full rounded border border-hairline bg-surface px-3.5 py-2 font-mono text-xs text-ink placeholder:text-ink-muted/60 focus:border-ink focus:outline-none disabled:opacity-60"
            />
          </div>
          <button
            type="submit"
            disabled={ingesting || !urlInput.trim()}
            className="inline-flex items-center justify-center gap-2 rounded bg-ink px-4 py-2 text-xs font-medium text-paper transition-colors hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {ingesting ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Cloning &amp; Indexing...
              </>
            ) : (
              <>
                Index Repository
                <ArrowRight className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </form>

        {displayError && (
          <p className="mt-2 font-mono text-xs text-rust">{displayError}</p>
        )}

        {repos.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
              Indexed:
            </span>
            {repos.map((repo) => {
              const active = repo.id === selectedRepoId;
              return (
                <div
                  key={repo.id}
                  className={`inline-flex items-center rounded border text-xs transition-colors ${
                    active
                      ? "border-ink bg-surface font-medium text-ink shadow-sm"
                      : "border-hairline bg-surface-muted/60 text-ink-muted hover:border-ink/40 hover:text-ink"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectRepo(repo.id)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 font-mono text-[11px]"
                  >
                    <FolderGit2 className="h-3 w-3" />
                    <span>
                      {repo.owner}/{repo.name}
                    </span>
                    <span className="text-[10px] text-ink-muted">
                      ({repo.total_commits}c)
                    </span>
                  </button>
                  <button
                    type="button"
                    title={`Remove ${repo.owner}/${repo.name}`}
                    onClick={() => void onDeleteRepo(repo.id)}
                    className="border-l border-hairline px-1.5 py-1 text-ink-muted transition-colors hover:text-rust"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
