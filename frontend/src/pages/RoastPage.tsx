import {
  EyeOff,
  FileWarning,
  Flame,
  Loader2,
  Moon,
  ShieldCheck,
  Square,
  Users,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { getRepoStats, streamRoast } from "../api/client";
import { CommitHeatmap } from "../charts/CommitHeatmap";
import { ContributorChart } from "../charts/ContributorChart";
import { CursedLeaderboard } from "../components/CursedLeaderboard";
import { LlmErrorBox } from "../components/LlmErrorBox";
import { MarkdownRenderer } from "../components/MarkdownRenderer";
import { ToolTraceList } from "../components/ToolTraceList";
import { useApiKey } from "../context/ApiKeyContext";
import type {
  RepoStatsResponse,
  RepoSummary,
  RoastIntensity,
  RoastSessionState,
} from "../types/api";

interface RoastPageProps {
  repo: RepoSummary | null;
  roastState: RoastSessionState;
  onUpdateRoast: (
    repoId: number,
    updater: (prev: RoastSessionState) => RoastSessionState
  ) => void;
}

const INTENSITIES: { value: RoastIntensity; label: string; hint: string }[] = [
  { value: "Mild", label: "Mild", hint: "Lighthearted banter" },
  { value: "Medium", label: "Medium", hint: "Sharp code-review roast" },
  { value: "Brutal", label: "Brutal", hint: "Unfiltered git discipline audit" },
];

export function RoastPage({ repo, roastState, onUpdateRoast }: RoastPageProps) {
  const { userApiKey, openKeyPanel } = useApiKey();
  const [stats, setStats] = useState<RepoStatsResponse | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!repo) {
      setStats(null);
      return;
    }
    let active = true;
    setStatsLoading(true);
    setStatsError(null);

    getRepoStats(repo.id, roastState.anonymise)
      .then((res) => {
        if (active) setStats(res);
      })
      .catch((err) => {
        if (active) {
          setStatsError(
            err instanceof Error ? err.message : "Failed to load commit stats"
          );
        }
      })
      .finally(() => {
        if (active) setStatsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [repo?.id, roastState.anonymise]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, [repo?.id]);

  if (!repo) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-16 text-center">
        <h1 className="font-serif text-3xl font-semibold text-ink">
          Select or index a repository to inspect its git habits.
        </h1>
        <p className="mt-3 text-sm text-ink-muted">
          Once indexed, the{" "}
          <code className="rounded bg-surface-muted px-1.5 py-0.5 text-xs">/roast</code>{" "}
          dashboard renders commit heatmaps, cursed commits, contributor breakdowns, and
          a live agentic roast.
        </p>
      </div>
    );
  }

  const runRoast = async () => {
    if (roastState.streaming) return;
    const repoId = repo.id;
    const { intensity, anonymise } = roastState;

    onUpdateRoast(repoId, (prev) => ({
      ...prev,
      content: "",
      toolCalls: [],
      error: null,
      streaming: true,
    }));

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamRoast(
        {
          repoId,
          intensity,
          anonymise,
          apiKey: userApiKey || undefined,
        },
        {
          onToolCall: (event) => {
            onUpdateRoast(repoId, (prev) => {
              if (event.status === "completed") {
                const idx = prev.toolCalls.findIndex(
                  (t) =>
                    t.step === event.step &&
                    t.tool === event.tool &&
                    t.status === "running"
                );
                if (idx >= 0) {
                  const updated = [...prev.toolCalls];
                  updated[idx] = event;
                  return { ...prev, toolCalls: updated };
                }
              }
              return { ...prev, toolCalls: [...prev.toolCalls, event] };
            });
          },
          onToken: (token) => {
            onUpdateRoast(repoId, (prev) => ({
              ...prev,
              content: prev.content + token,
            }));
          },
          onError: (message, needsApiKey) => {
            onUpdateRoast(repoId, (prev) => ({
              ...prev,
              error: message,
              streaming: false,
            }));
            if (needsApiKey ?? true) {
              openKeyPanel(message);
            }
          },
          onDone: () => {
            onUpdateRoast(repoId, (prev) => ({
              ...prev,
              streaming: false,
            }));
          },
        },
        controller.signal
      );
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        onUpdateRoast(repoId, (prev) => ({
          ...prev,
          error: err instanceof Error ? err.message : "Failed to stream roast",
          streaming: false,
        }));
      }
    } finally {
      onUpdateRoast(repoId, (prev) => ({
        ...prev,
        streaming: false,
        toolCalls: prev.toolCalls.map((t) =>
          t.status === "running" ? { ...t, status: "completed" } : t
        ),
      }));
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  };

  const maxChurn = stats?.file_hotspots[0]?.total_churn || 1;

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-5 py-6">
      {/* Controls & Agentic Roast Dossier */}
      <section className="rounded border border-hairline bg-surface p-5">
        <div className="flex flex-col justify-between gap-4 border-b border-hairline pb-4 lg:flex-row lg:items-center">
          <div>
            <div className="flex items-center gap-2 text-rust">
              <Flame className="h-4 w-4" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                Agentic Git Habit Roast
              </span>
            </div>
            <h1 className="mt-1 font-serif text-2xl font-semibold text-ink">
              {repo.owner}/{repo.name} — Engineering Dossier
            </h1>
            <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-muted">
              <ShieldCheck className="h-3.5 w-3.5 text-pine" />
              Roasts work habits only (commit timing, message discipline, diff sizes, file churn).
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {/* Intensity selector */}
            <div className="inline-flex rounded border border-hairline bg-paper p-0.5">
              {INTENSITIES.map((opt) => {
                const active = roastState.intensity === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    title={opt.hint}
                    disabled={roastState.streaming}
                    onClick={() =>
                      onUpdateRoast(repo.id, (prev) => ({
                        ...prev,
                        intensity: opt.value,
                      }))
                    }
                    className={`rounded px-3 py-1.5 font-mono text-xs transition-colors disabled:opacity-60 ${
                      active
                        ? "bg-ink font-semibold text-paper"
                        : "text-ink-muted hover:text-ink"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            {/* Anonymise toggle */}
            <label className="inline-flex cursor-pointer items-center gap-2 rounded border border-hairline bg-paper px-3 py-1.5 font-mono text-xs text-ink select-none">
              <input
                type="checkbox"
                checked={roastState.anonymise}
                disabled={roastState.streaming}
                onChange={(e) =>
                  onUpdateRoast(repo.id, (prev) => ({
                    ...prev,
                    anonymise: e.target.checked,
                  }))
                }
                className="accent-rust"
              />
              <EyeOff className="h-3.5 w-3.5 text-ink-muted" />
              <span>Anonymise</span>
            </label>

            {roastState.streaming ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="inline-flex items-center gap-1.5 rounded border border-rust bg-rust px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rust-hover"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop Roast
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void runRoast()}
                className="inline-flex items-center gap-1.5 rounded bg-rust px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rust-hover"
              >
                <Flame className="h-3.5 w-3.5" />
                {roastState.content ? "Re-roast Repo" : "Generate Roast"}
              </button>
            )}
          </div>
        </div>

        {/* Live SSE tool trace & streamed roast */}
        <div className="mt-4">
          <ToolTraceList toolCalls={roastState.toolCalls} />

          {roastState.error && <LlmErrorBox message={roastState.error} />}

          {roastState.content ? (
            <div className="rounded border border-hairline bg-paper/50 p-5">
              <MarkdownRenderer content={roastState.content} />
              {roastState.streaming && (
                <span className="mt-1 inline-block h-3.5 w-1.5 animate-subtle-pulse bg-rust align-middle" />
              )}
            </div>
          ) : roastState.streaming ? (
            <div className="flex items-center gap-2 rounded border border-hairline bg-paper/50 px-4 py-6 font-mono text-xs text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin text-rust" />
              <span>Auditing commit history and crafting work-habit awards...</span>
            </div>
          ) : (
            <p className="font-mono text-xs text-ink-muted">
              Instant SQLite analytics are loaded below. Click{" "}
              <strong className="text-ink">Generate Roast</strong> to run the live agentic
              audit and hand out per-contributor work-habit awards.
            </p>
          )}
        </div>
      </section>

      {/* Instant SQLite Analytics Layer */}
      {statsError && (
        <div className="rounded border border-rust/40 bg-rust-soft px-4 py-3 font-mono text-xs text-rust">
          {statsError}
        </div>
      )}

      {statsLoading && !stats ? (
        <div className="flex items-center gap-2 rounded border border-hairline bg-surface p-6 font-mono text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading SQLite commit telemetry...
        </div>
      ) : stats ? (
        <>
          {/* Summary KPI strip */}
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded border border-hairline bg-surface p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                Analyzed Commits
              </p>
              <p className="mt-1 font-mono text-2xl font-semibold text-ink">
                {stats.summary.total_commits}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                Avg diff {stats.summary.avg_diff_size} lines
              </p>
            </div>

            <div className="rounded border border-hairline bg-surface p-4">
              <p className="flex items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                <Users className="h-3 w-3" /> Contributors
              </p>
              <p className="mt-1 font-mono text-2xl font-semibold text-ink">
                {stats.summary.unique_contributors}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                {stats.anonymised ? "Masked (Dev A…)" : "Real git authors"}
              </p>
            </div>

            <div className="rounded border border-hairline bg-surface p-4">
              <p className="flex items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                <Moon className="h-3 w-3 text-rust" /> Late-Night (22–04h)
              </p>
              <p className="mt-1 font-mono text-2xl font-semibold text-rust">
                {stats.summary.late_night_commits}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                {Math.round(
                  (stats.summary.late_night_commits /
                    Math.max(1, stats.summary.total_commits)) *
                    100
                )}
                % of commits
              </p>
            </div>

            <div className="rounded border border-hairline bg-surface p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                Weekend Commits
              </p>
              <p className="mt-1 font-mono text-2xl font-semibold text-ink">
                {stats.summary.weekend_commits}
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                Sat + Sun activity
              </p>
            </div>

            <div className="rounded border border-hairline bg-surface p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                Line Churn
              </p>
              <p className="mt-1 font-mono text-lg font-semibold">
                <span className="text-pine">
                  +{stats.summary.total_insertions.toLocaleString()}
                </span>{" "}
                <span className="text-rust">
                  -{stats.summary.total_deletions.toLocaleString()}
                </span>
              </p>
              <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                Across {repo.total_files} indexed files
              </p>
            </div>
          </section>

          {/* Heatmap + Contributor chart */}
          <section className="grid gap-5 lg:grid-cols-[1.35fr_1fr]">
            <CommitHeatmap cells={stats.heatmap} />
            <ContributorChart contributors={stats.contributors} />
          </section>

          {/* Cursed commits + Hotspots */}
          <section className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
            <CursedLeaderboard commits={stats.cursed_commits} repoUrl={stats.url} />

            <div className="space-y-5">
              {/* File hotspots */}
              <div className="rounded border border-hairline bg-surface p-5">
                <h2 className="flex items-center gap-2 font-serif text-lg font-semibold text-ink">
                  <FileWarning className="h-4 w-4 text-rust" />
                  File Churn Hotspots
                </h2>
                <p className="font-mono text-[11px] text-ink-muted">
                  Files touched most frequently across recent commits
                </p>

                <div className="mt-4 space-y-2.5">
                  {stats.file_hotspots.map((file) => {
                    const pct = Math.max(
                      6,
                      Math.round((file.total_churn / maxChurn) * 100)
                    );
                    return (
                      <div key={file.file_path} className="space-y-1">
                        <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                          <span className="truncate font-medium text-ink">
                            {file.file_path}
                          </span>
                          <span className="shrink-0 text-ink-muted">
                            {file.touch_count}× ·{" "}
                            <span className="text-pine">+{file.insertions}</span>/
                            <span className="text-rust">-{file.deletions}</span>
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
                          <div
                            style={{ width: `${pct}%` }}
                            className="h-full rounded-full bg-ink"
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Contributor table */}
              <div className="rounded border border-hairline bg-surface p-5">
                <h2 className="font-serif text-lg font-semibold text-ink">
                  Contributor Discipline Breakdown
                </h2>
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full border-collapse text-left font-mono text-[11px]">
                    <thead>
                      <tr className="border-b border-hairline text-ink-muted">
                        <th className="py-2 pr-2 font-medium">Author</th>
                        <th className="px-2 py-2 text-right font-medium">Commits</th>
                        <th className="px-2 py-2 text-right font-medium">Avg Diff</th>
                        <th className="px-2 py-2 text-right font-medium">Late %</th>
                        <th className="py-2 pl-2 text-right font-medium">Wknd</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stats.contributors.slice(0, 12).map((c) => (
                        <tr
                          key={c.author_name}
                          className="border-t border-hairline/70 text-ink"
                        >
                          <td className="py-2 pr-2 font-medium">{c.author_name}</td>
                          <td className="px-2 py-2 text-right">{c.commits}</td>
                          <td className="px-2 py-2 text-right">{c.avg_diff_size}</td>
                          <td
                            className={`px-2 py-2 text-right ${
                              c.late_night_pct >= 20 ? "font-semibold text-rust" : ""
                            }`}
                          >
                            {c.late_night_pct}%
                          </td>
                          <td className="py-2 pl-2 text-right">{c.weekend_commits}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
