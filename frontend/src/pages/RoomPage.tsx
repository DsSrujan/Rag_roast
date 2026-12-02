import {
  AlertCircle,
  ArrowLeft,
  ArrowUp,
  Check,
  Copy,
  ExternalLink,
  Flame,
  Loader2,
  LogOut,
  Terminal,
  UserRound,
  Users,
} from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CitationList } from "../components/CitationList";
import { MarkdownRenderer } from "../components/MarkdownRenderer";
import { ToolTraceList } from "../components/ToolTraceList";
import { useRoomSession } from "../context/RoomContext";

export function RoomPage() {
  const { roomId } = useParams<{ roomId: string }>();
  const navigate = useNavigate();
  const {
    room,
    loading,
    loadError,
    displayName,
    messages,
    participants,
    wsStatus,
    activeAi,
    enterRoom,
    setDisplayName,
    sendRoomChat,
    leaveRoom,
    clearUnread,
  } = useRoomSession();

  const [nameDraft, setNameDraft] = useState(displayName);
  const [input, setInput] = useState("");
  const [askAi, setAskAi] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);

  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (roomId) {
      enterRoom(roomId);
      clearUnread();
    }
  }, [roomId, enterRoom, clearUnread]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, activeAi?.content, activeAi?.toolCalls.length]);

  const handleJoinSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!nameDraft.trim()) return;
    setDisplayName(nameDraft);
  };

  const handleCopyInvite = () => {
    void navigator.clipboard.writeText(window.location.href);
    setCopiedLink(true);
    setTimeout(() => setCopiedLink(false), 1800);
  };

  const handleSend = () => {
    const trimmed = input.trim();
    if (!trimmed || wsStatus !== "connected") return;
    sendRoomChat(trimmed, askAi);
    setInput("");
  };

  const handleComposerSubmit = (e: FormEvent) => {
    e.preventDefault();
    handleSend();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  if (loading) {
    return (
      <div className="mx-auto flex max-w-5xl items-center gap-2 px-5 py-16 font-mono text-xs text-ink-muted">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading team room...
      </div>
    );
  }

  if (loadError || !room) {
    return (
      <div className="mx-auto max-w-xl px-5 py-16 text-center">
        <h1 className="font-serif text-2xl font-semibold text-ink">Room unavailable</h1>
        <p className="mt-2 font-mono text-xs text-rust">
          {loadError || "Room could not be found."}
        </p>
        <Link
          to="/"
          className="mt-5 inline-flex items-center gap-1.5 rounded border border-ink bg-ink px-4 py-2 text-xs font-medium text-paper"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Codebase Chat
        </Link>
      </div>
    );
  }

  if (!displayName) {
    return (
      <div className="mx-auto max-w-md px-5 py-16">
        <div className="rounded border border-hairline bg-surface p-6">
          <p className="font-mono text-[11px] uppercase tracking-wider text-ink-muted">
            Team Collaboration Room · #{room.id}
          </p>
          <h1 className="mt-1 font-serif text-2xl font-semibold text-ink">
            Join {room.repo_owner}/{room.repo_name}
          </h1>
          <p className="mt-2 text-xs leading-relaxed text-ink-muted">
            Enter a display name to chat with teammates live and query the codebase together
            using <code className="rounded bg-surface-muted px-1">@ai</code>. No login
            required.
          </p>

          <form onSubmit={handleJoinSubmit} className="mt-5 space-y-3">
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-wider text-ink-muted">
                Display Name
              </label>
              <input
                type="text"
                autoFocus
                maxLength={40}
                value={nameDraft}
                onChange={(e) => setNameDraft(e.target.value)}
                placeholder="e.g. Alice"
                className="mt-1.5 w-full rounded border border-hairline bg-paper px-3 py-2 text-sm text-ink focus:border-ink focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={!nameDraft.trim()}
              className="w-full rounded bg-ink px-4 py-2.5 text-xs font-medium text-paper transition-colors hover:bg-ink/90 disabled:opacity-45"
            >
              Enter Room
            </button>
          </form>
        </div>
      </div>
    );
  }

  const aiMentioned = /(?:^|\s)@ai\b/i.test(input);
  const willTriggerAi = askAi || aiMentioned;

  return (
    <div className="mx-auto grid max-w-7xl gap-5 px-5 py-6 lg:grid-cols-[270px_1fr]">
      {/* Left Room Info & Live Presence Sidebar */}
      <aside className="space-y-4">
        <div className="rounded border border-hairline bg-surface p-4">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="font-mono text-[10px] uppercase tracking-wider text-ink-muted">
                Room #{room.id}
              </p>
              <h2 className="mt-1 truncate font-mono text-sm font-semibold text-ink">
                {room.repo_owner}/{room.repo_name}
              </h2>
            </div>
            <a
              href={room.repo_url}
              target="_blank"
              rel="noreferrer"
              className="rounded border border-hairline p-1.5 text-ink-muted transition-colors hover:border-ink hover:text-ink"
              title="Open on GitHub"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </div>

          <button
            type="button"
            onClick={handleCopyInvite}
            className="mt-3 flex w-full items-center justify-center gap-1.5 rounded border border-hairline bg-paper px-3 py-2 font-mono text-xs text-ink transition-colors hover:border-ink"
          >
            {copiedLink ? (
              <>
                <Check className="h-3.5 w-3.5 text-pine" />
                Invite Link Copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy Room Link
              </>
            )}
          </button>

          <Link
            to="/roast"
            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded border border-rust bg-rust-soft px-3 py-2 text-xs font-medium text-rust transition-colors hover:bg-rust hover:text-white"
          >
            <Flame className="h-3.5 w-3.5" />
            Open Roast Dashboard
          </Link>

          <button
            type="button"
            onClick={() => {
              leaveRoom();
              navigate("/");
            }}
            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded border border-hairline px-3 py-1.5 font-mono text-[11px] text-ink-muted transition-colors hover:border-rust hover:text-rust"
          >
            <LogOut className="h-3 w-3" />
            Leave Room
          </button>
        </div>

        <div className="rounded border border-hairline bg-surface p-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-ink-muted">
              <Users className="h-3.5 w-3.5" />
              In Room ({participants.length})
            </h3>
            <span
              className={`inline-flex items-center gap-1 font-mono text-[10px] ${
                wsStatus === "connected" ? "text-pine" : "text-rust"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  wsStatus === "connected" ? "bg-pine" : "bg-rust"
                }`}
              />
              {wsStatus === "connected" ? "Live" : wsStatus}
            </span>
          </div>

          <ul className="mt-3 space-y-1.5">
            {participants.map((person, idx) => (
              <li
                key={`${person}-${idx}`}
                className="flex items-center justify-between rounded border border-hairline/70 bg-paper px-2.5 py-1.5 font-mono text-xs text-ink"
              >
                <span className="flex items-center gap-1.5 truncate">
                  <UserRound className="h-3 w-3 shrink-0 text-pine" />
                  <span className="truncate">{person}</span>
                </span>
                {person === displayName && (
                  <span className="text-[10px] text-ink-muted">you</span>
                )}
              </li>
            ))}
          </ul>

          <button
            type="button"
            onClick={() => {
              setNameDraft(displayName);
              setDisplayName("");
            }}
            className="mt-3 font-mono text-[11px] text-ink-muted underline underline-offset-2 hover:text-ink"
          >
            Change display name ({displayName})
          </button>
        </div>
      </aside>

      {/* Main Realtime Room Feed */}
      <section className="flex min-h-[580px] flex-col rounded border border-hairline bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-5 py-3">
          <div>
            <h1 className="font-serif text-lg font-semibold text-ink">
              Team Room · {room.repo_owner}/{room.repo_name}
            </h1>
            <p className="font-mono text-[11px] text-ink-muted">
              Chat live with teammates · You stay connected while browsing Roast Repo
            </p>
          </div>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {messages.length === 0 && !activeAi ? (
            <div className="py-12 text-center">
              <p className="font-serif text-xl font-medium text-ink">
                Room is ready for your team.
              </p>
              <p className="mt-1.5 text-xs text-ink-muted">
                Share the invite link from the sidebar, say hello to teammates, or ask{" "}
                <code className="rounded bg-surface-muted px-1">@ai</code> a question about{" "}
                <span className="font-mono">{room.repo_name}</span>.
              </p>
            </div>
          ) : (
            messages.map((msg) => {
              if (msg.role === "assistant") {
                return (
                  <div
                    key={msg.id}
                    className="rounded border border-hairline bg-paper/60 p-4"
                  >
                    <div className="mb-2 flex items-center justify-between font-mono text-[11px] text-ink-muted">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-pine">
                        <Terminal className="h-3 w-3" />
                        {msg.author_name}
                      </span>
                      <span>{msg.created_at.slice(11, 16)} UTC</span>
                    </div>
                    <MarkdownRenderer content={msg.content} />
                    <CitationList citations={msg.citations ?? []} />
                  </div>
                );
              }

              const isMe = msg.author_name === displayName;
              return (
                <div
                  key={msg.id}
                  className={`flex flex-col ${isMe ? "items-end" : "items-start"}`}
                >
                  <div className="mb-1 flex items-center gap-2 font-mono text-[10px] text-ink-muted">
                    <span className="font-medium text-ink">{msg.author_name}</span>
                    <span>{msg.created_at.slice(11, 16)}</span>
                  </div>
                  <div
                    className={`max-w-2xl rounded border px-3.5 py-2 text-sm ${
                      isMe
                        ? "border-ink bg-ink text-paper"
                        : "border-hairline bg-paper text-ink"
                    }`}
                  >
                    {msg.content}
                  </div>
                </div>
              );
            })
          )}

          {activeAi && (
            <div className="rounded border border-pine/40 bg-paper/70 p-4">
              <div className="mb-2 flex items-center justify-between font-mono text-[11px]">
                <span className="inline-flex items-center gap-1.5 font-semibold text-pine">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  RepoRoast AI
                </span>
                <span className="text-ink-muted">asked by {activeAi.triggeredBy}</span>
              </div>

              <ToolTraceList toolCalls={activeAi.toolCalls} />

              {activeAi.error ? (
                <div className="flex items-start gap-2 rounded border border-rust/40 bg-rust-soft px-3 py-2 text-xs text-rust">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{activeAi.error}</span>
                </div>
              ) : activeAi.content ? (
                <>
                  <MarkdownRenderer content={activeAi.content} />
                  <span className="mt-1 inline-block h-3.5 w-1.5 animate-subtle-pulse bg-pine align-middle" />
                </>
              ) : (
                <p className="animate-subtle-pulse font-mono text-xs text-ink-muted">
                  Inspecting codebase for the room...
                </p>
              )}
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        <form
          onSubmit={handleComposerSubmit}
          className="border-t border-hairline bg-paper/60 p-3.5"
        >
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setAskAi((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-[11px] transition-colors ${
                askAi
                  ? "border-pine bg-pine text-white"
                  : "border-hairline bg-surface text-ink-muted hover:border-ink hover:text-ink"
              }`}
            >
              <Terminal className="h-3 w-3" />
              Ask AI {askAi ? "ON" : "OFF"}
            </button>

            <span className="font-mono text-[11px] text-ink-muted">
              {willTriggerAi
                ? "AI will investigate and reply to the whole room"
                : "Teammate chat mode · prefix @ai to summon AI"}
            </span>
          </div>

          <div className="flex items-end gap-2.5">
            <textarea
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={wsStatus !== "connected"}
              placeholder={
                askAi
                  ? `Ask RepoRoast AI about ${room.repo_name}...`
                  : "Message teammates, or type @ai <question>..."
              }
              className="flex-1 resize-none rounded border border-hairline bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted/60 focus:border-ink focus:outline-none disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={wsStatus !== "connected" || !input.trim()}
              className={`inline-flex h-10 items-center gap-1.5 rounded px-4 text-xs font-medium text-white transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${
                willTriggerAi ? "bg-pine hover:bg-pine/90" : "bg-ink hover:bg-ink/90"
              }`}
            >
              {willTriggerAi ? "Ask AI" : "Send"}
              <ArrowUp className="h-3.5 w-3.5" />
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
