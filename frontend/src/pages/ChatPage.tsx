import {
  ArrowUp,
  ExternalLink,
  FileCode2,
  GitCommitHorizontal,
  Layers,
  RotateCcw,
  Square,
  Users,
} from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { createRoom, listRooms, streamChat } from "../api/client";
import { CitationList } from "../components/CitationList";
import { LlmErrorBox } from "../components/LlmErrorBox";
import { MarkdownRenderer } from "../components/MarkdownRenderer";
import { ToolTraceList } from "../components/ToolTraceList";
import { useApiKey } from "../context/ApiKeyContext";
import type {
  ChatThreadMessage,
  ChatTurn,
  RepoDetail,
  RepoSummary,
  RoomSummary,
} from "../types/api";

interface ChatPageProps {
  repo: RepoSummary | null;
  repoDetail: RepoDetail | null;
  messages: ChatThreadMessage[];
  onUpdateMessages: (
    repoId: number,
    updater: (prev: ChatThreadMessage[]) => ChatThreadMessage[]
  ) => void;
}

const STARTER_PROMPTS = [
  "Explain this codebase and its main architecture",
  "Where is the core functionality implemented?",
  "Which files have the highest commit churn?",
  "Summarize the main themes in recent commits",
];

function nextId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function ChatPage({
  repo,
  repoDetail,
  messages,
  onUpdateMessages,
}: ChatPageProps) {
  const [input, setInput] = useState("");
  const [sidebarTab, setSidebarTab] = useState<"tree" | "readme">("tree");
  const [streaming, setStreaming] = useState(false);
  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [creatingRoom, setCreatingRoom] = useState(false);
  const { userApiKey, openKeyPanel } = useApiKey();
  const navigate = useNavigate();
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!repo) {
      setRooms([]);
      return;
    }
    let active = true;
    listRooms(repo.id)
      .then((items) => {
        if (active) setRooms(items);
      })
      .catch(() => {
        if (active) setRooms([]);
      });
    return () => {
      active = false;
    };
  }, [repo?.id]);

  const handleCreateRoom = async () => {
    if (!repo || creatingRoom) return;
    setCreatingRoom(true);
    try {
      const created = await createRoom(repo.id);
      navigate(`/room/${created.id}`);
    } finally {
      setCreatingRoom(false);
    }
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, [repo?.id]);

  const fileList = useMemo(() => {
    if (!repoDetail?.file_tree) return [];
    return repoDetail.file_tree.split(/\r?\n/).filter(Boolean);
  }, [repoDetail?.file_tree]);

  if (!repo) {
    return (
      <div className="mx-auto max-w-3xl px-5 py-16 text-center">
        <h1 className="font-serif text-3xl font-semibold text-ink">
          Inspect any public GitHub codebase.
        </h1>
        <p className="mt-3 text-sm leading-relaxed text-ink-muted">
          Paste a{" "}
          <code className="rounded bg-surface-muted px-1.5 py-0.5 text-xs">
            https://github.com/OWNER/REPO
          </code>{" "}
          URL above to shallow-clone up to 300 commits, index AST code chunks, and chat
          with verified GitHub <code className="rounded bg-surface-muted px-1 py-0.5 text-xs">file:line</code> citations.
        </p>
      </div>
    );
  }

  const sendPrompt = async (rawPrompt: string) => {
    const prompt = rawPrompt.trim();
    if (!prompt || streaming) return;

    const repoId = repo.id;
    const history: ChatTurn[] = messages
      .filter((m) => !m.error && m.content.trim().length > 0)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    const userMsg: ChatThreadMessage = {
      id: nextId(),
      role: "user",
      content: prompt,
    };
    const assistantId = nextId();
    const assistantMsg: ChatThreadMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolCalls: [],
      citations: [],
      streaming: true,
    };

    setInput("");
    setStreaming(true);
    onUpdateMessages(repoId, (prev) => [...prev, userMsg, assistantMsg]);

    const controller = new AbortController();
    abortRef.current = controller;

    const patchAssistant = (
      updater: (msg: ChatThreadMessage) => ChatThreadMessage
    ) => {
      onUpdateMessages(repoId, (prev) =>
        prev.map((m) => (m.id === assistantId ? updater(m) : m))
      );
    };

    try {
      await streamChat(
        {
          repoId,
          message: prompt,
          history,
          apiKey: userApiKey || undefined,
        },
        {
          onToolCall: (event) => {
            patchAssistant((msg) => {
              const current = msg.toolCalls ?? [];
              if (event.status === "completed") {
                const idx = current.findIndex(
                  (t) =>
                    t.step === event.step &&
                    t.tool === event.tool &&
                    t.status === "running"
                );
                if (idx >= 0) {
                  const updated = [...current];
                  updated[idx] = event;
                  return { ...msg, toolCalls: updated };
                }
              }
              return { ...msg, toolCalls: [...current, event] };
            });
          },
          onToken: (token) => {
            patchAssistant((msg) => ({
              ...msg,
              content: msg.content + token,
            }));
          },
          onCitations: (citations) => {
            patchAssistant((msg) => ({
              ...msg,
              citations,
            }));
          },
          onError: (message, needsApiKey) => {
            patchAssistant((msg) => ({
              ...msg,
              error: message,
              streaming: false,
            }));
            if (needsApiKey ?? true) {
              openKeyPanel(message);
            }
          },
          onDone: () => {
            patchAssistant((msg) => ({
              ...msg,
              streaming: false,
            }));
          },
        },
        controller.signal
      );
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        patchAssistant((msg) => ({
          ...msg,
          error: err instanceof Error ? err.message : "Failed to stream response",
          streaming: false,
        }));
      }
    } finally {
      patchAssistant((msg) => ({
        ...msg,
        streaming: false,
        toolCalls: (msg.toolCalls ?? []).map((t) =>
          t.status === "running" ? { ...t, status: "completed" } : t
        ),
      }));
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
      setStreaming(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendPrompt(input);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendPrompt(input);
    }
  };

  return (
    <div className="mx-auto grid max-w-7xl gap-5 px-5 py-6 lg:grid-cols-[290px_1fr]">
      <aside className="space-y-4">
        <div className="rounded border border-hairline bg-surface p-4">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
                Active Repository
              </p>
              <h2 className="mt-1 truncate font-mono text-sm font-semibold text-ink">
                {repo.owner}/{repo.name}
              </h2>
            </div>
            <a
              href={repo.url}
              target="_blank"
              rel="noreferrer"
              className="rounded border border-hairline p-1.5 text-ink-muted transition-colors hover:border-ink hover:text-ink"
              title="Open on GitHub"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </div>

          <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-hairline pt-3 text-center">
            <div>
              <dt className="flex items-center justify-center gap-1 font-mono text-[10px] uppercase text-ink-muted">
                <FileCode2 className="h-3 w-3" /> Files
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold">{repo.total_files}</dd>
            </div>
            <div>
              <dt className="flex items-center justify-center gap-1 font-mono text-[10px] uppercase text-ink-muted">
                <Layers className="h-3 w-3" /> Chunks
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold">{repo.total_chunks}</dd>
            </div>
            <div>
              <dt className="flex items-center justify-center gap-1 font-mono text-[10px] uppercase text-ink-muted">
                <GitCommitHorizontal className="h-3 w-3" /> Commits
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold">{repo.total_commits}</dd>
            </div>
          </dl>

          <Link
            to="/roast"
            className="mt-4 block w-full rounded border border-rust bg-rust-soft px-3 py-2 text-center text-xs font-medium text-rust transition-colors hover:bg-rust hover:text-white"
          >
            Open /roast Dashboard →
          </Link>

          <button
            type="button"
            onClick={() => void handleCreateRoom()}
            disabled={creatingRoom}
            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded border border-ink bg-ink px-3 py-2 text-xs font-medium text-paper transition-colors hover:bg-ink/90 disabled:opacity-60"
          >
            <Users className="h-3.5 w-3.5" />
            {creatingRoom ? "Creating Room..." : "Start Team Room"}
          </button>

          {rooms.length > 0 && (
            <div className="mt-3 border-t border-hairline pt-2.5">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                Recent Rooms
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {rooms.slice(0, 4).map((r) => (
                  <Link
                    key={r.id}
                    to={`/room/${r.id}`}
                    className="rounded border border-hairline bg-paper px-2 py-0.5 font-mono text-[11px] text-ink transition-colors hover:border-ink"
                  >
                    #{r.id}
                  </Link>
                ))}
              </div>
            </div>
          )}
        </div>

        {repoDetail && (
          <div className="rounded border border-hairline bg-surface">
            <div className="flex border-b border-hairline">
              <button
                type="button"
                onClick={() => setSidebarTab("tree")}
                className={`flex-1 px-3 py-2 font-mono text-[11px] uppercase tracking-wider transition-colors ${
                  sidebarTab === "tree"
                    ? "border-b-2 border-ink font-semibold text-ink"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                Files ({fileList.length})
              </button>
              <button
                type="button"
                onClick={() => setSidebarTab("readme")}
                className={`flex-1 px-3 py-2 font-mono text-[11px] uppercase tracking-wider transition-colors ${
                  sidebarTab === "readme"
                    ? "border-b-2 border-ink font-semibold text-ink"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                README
              </button>
            </div>

            {sidebarTab === "tree" ? (
              <div className="max-h-96 overflow-y-auto p-2">
                {fileList.length === 0 ? (
                  <p className="p-2 font-mono text-xs text-ink-muted">No files indexed.</p>
                ) : (
                  <ul className="space-y-0.5">
                    {fileList.map((filePath) => (
                      <li key={filePath}>
                        <button
                          type="button"
                          onClick={() =>
                            setInput((prev) =>
                              prev.trim()
                                ? `${prev} ${filePath}`
                                : `Explain ${filePath} and its git history`
                            )
                          }
                          title="Click to reference in prompt"
                          className="w-full truncate rounded px-2 py-1 text-left font-mono text-[11px] text-ink-muted transition-colors hover:bg-paper hover:text-ink"
                        >
                          {filePath}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ) : (
              <pre className="max-h-96 overflow-auto whitespace-pre-wrap p-3 text-[11px] leading-relaxed text-ink-muted">
                {repoDetail.readme_content || "No README found."}
              </pre>
            )}
          </div>
        )}
      </aside>

      <section className="flex min-h-[560px] flex-col rounded border border-hairline bg-surface">
        <div className="flex items-center justify-between border-b border-hairline px-5 py-3">
          <div>
            <h1 className="font-serif text-lg font-semibold text-ink">
              Codebase Q&amp;A · {repo.owner}/{repo.name}
            </h1>
            <p className="font-mono text-[11px] text-ink-muted">
              Bounded RAG tool loop · Python-mapped GitHub citations
            </p>
          </div>
          {messages.length > 0 && !streaming && (
            <button
              type="button"
              onClick={() => onUpdateMessages(repo.id, () => [])}
              className="inline-flex items-center gap-1.5 rounded border border-hairline px-2.5 py-1 font-mono text-[11px] text-ink-muted transition-colors hover:border-ink hover:text-ink"
            >
              <RotateCcw className="h-3 w-3" />
              Clear
            </button>
          )}
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center py-10 text-center">
              <p className="font-serif text-xl font-medium text-ink">
                Ask about architecture, symbols, or commit history
              </p>
              <p className="mt-1.5 max-w-md text-xs text-ink-muted">
                Every code-level answer invokes repository tools and attaches verified GitHub{" "}
                <code className="rounded bg-surface-muted px-1">file:line</code> links.
              </p>
              <div className="mt-6 grid w-full max-w-xl gap-2 sm:grid-cols-2">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => void sendPrompt(prompt)}
                    className="rounded border border-hairline bg-paper px-3.5 py-2.5 text-left text-xs text-ink transition-colors hover:border-ink hover:bg-surface"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) =>
              msg.role === "user" ? (
                <div key={msg.id} className="flex justify-end">
                  <div className="max-w-2xl rounded border border-ink bg-ink px-4 py-2.5 text-sm text-paper">
                    {msg.content}
                  </div>
                </div>
              ) : (
                <div
                  key={msg.id}
                  className="rounded border border-hairline bg-paper/50 p-4"
                >
                  <ToolTraceList toolCalls={msg.toolCalls ?? []} />

                  {msg.error ? (
                    <LlmErrorBox message={msg.error} />
                  ) : msg.content ? (
                    <MarkdownRenderer content={msg.content} />
                  ) : msg.streaming ? (
                    <p className="animate-subtle-pulse font-mono text-xs text-ink-muted">
                      Investigating repository...
                    </p>
                  ) : null}

                  {msg.streaming && msg.content && (
                    <span className="mt-1 inline-block h-3.5 w-1.5 animate-subtle-pulse bg-ink align-middle" />
                  )}

                  <CitationList citations={msg.citations ?? []} />
                </div>
              )
            )
          )}
          <div ref={bottomRef} />
        </div>

        <form
          onSubmit={handleSubmit}
          className="border-t border-hairline bg-paper/60 p-3.5"
        >
          <div className="flex items-end gap-2.5">
            <textarea
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={`Ask about ${repo.owner}/${repo.name} (Enter to send, Shift+Enter for newline)...`}
              disabled={streaming}
              className="flex-1 resize-none rounded border border-hairline bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted/60 focus:border-ink focus:outline-none disabled:opacity-70"
            />
            {streaming ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="inline-flex h-10 items-center gap-1.5 rounded border border-rust bg-rust px-4 text-xs font-medium text-white transition-colors hover:bg-rust-hover"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="inline-flex h-10 items-center gap-1.5 rounded bg-ink px-4 text-xs font-medium text-paper transition-colors hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-45"
              >
                Ask
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
