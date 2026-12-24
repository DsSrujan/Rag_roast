import { Flame, GitBranch, KeyRound, MessageSquareCode, Users, X } from "lucide-react";
import { NavLink, useNavigate } from "react-router-dom";
import { useApiKey } from "../context/ApiKeyContext";
import { useRoomSession } from "../context/RoomContext";
import type { HealthResponse } from "../types/api";

interface TopNavProps {
  health: HealthResponse | null;
  healthError: string | null;
}

export function TopNav({ health, healthError }: TopNavProps) {
  const { activeRoomId, participants, wsStatus, unreadCount, leaveRoom } =
    useRoomSession();
  const { userApiKey, promptReason, toggleKeyPanel } = useApiKey();
  const navigate = useNavigate();

  return (
    <header className="border-b border-hairline bg-surface">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-4 sm:gap-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded border border-ink bg-ink text-paper">
              <GitBranch className="h-4 w-4" />
            </div>
            <div>
              <span className="font-serif text-xl font-semibold tracking-tight text-ink">
                RepoRoast
              </span>
              <span className="ml-2 hidden border-l border-hairline pl-2 font-mono text-[11px] uppercase tracking-wider text-ink-muted sm:inline">
                RAG + Git Analytics
              </span>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded border border-hairline bg-paper p-0.5">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-surface text-ink shadow-sm ring-1 ring-hairline"
                    : "text-ink-muted hover:text-ink"
                }`
              }
            >
              <MessageSquareCode className="h-3.5 w-3.5" />
              Chat Codebase
            </NavLink>
            <NavLink
              to="/roast"
              className={({ isActive }) =>
                `flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-rust text-white shadow-sm"
                    : "text-ink-muted hover:text-rust"
                }`
              }
            >
              <Flame className="h-3.5 w-3.5" />
              Roast Repo
            </NavLink>
            {activeRoomId && (
              <div className="flex items-center">
                <NavLink
                  to={`/room/${activeRoomId}`}
                  className={({ isActive }) =>
                    `flex items-center gap-1.5 rounded-l px-3 py-1.5 font-mono text-xs font-medium transition-colors ${
                      isActive
                        ? "bg-pine text-white shadow-sm"
                        : "bg-pine-soft text-pine hover:bg-pine hover:text-white"
                    }`
                  }
                >
                  <Users className="h-3.5 w-3.5" />
                  <span>Room #{activeRoomId}</span>
                  {wsStatus === "connected" && (
                    <span className="text-[10px] opacity-85">
                      ({participants.length})
                    </span>
                  )}
                  {unreadCount > 0 && (
                    <span className="rounded bg-rust px-1.5 py-0.2 text-[10px] font-semibold text-white">
                      {unreadCount}
                    </span>
                  )}
                </NavLink>
                <button
                  type="button"
                  title="Leave Team Room"
                  onClick={() => {
                    leaveRoom();
                    navigate("/");
                  }}
                  className="rounded-r border-l border-pine/20 bg-pine-soft px-1.5 py-1.5 text-pine transition-colors hover:bg-rust hover:text-white"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </nav>
        </div>

        <div className="flex items-center gap-2.5 font-mono text-[11px]">
          <button
            type="button"
            onClick={toggleKeyPanel}
            title="Optional: paste your own Groq API key if the shared free-tier key hits a limit"
            className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 transition-colors ${
              promptReason
                ? "border-rust bg-rust-soft text-rust"
                : userApiKey
                  ? "border-pine/40 bg-pine-soft text-pine"
                  : "border-hairline bg-paper text-ink-muted hover:border-ink hover:text-ink"
            }`}
          >
            <KeyRound className="h-3 w-3" />
            <span>
              {userApiKey ? "Using Own Key" : promptReason ? "Add Groq Key" : "API Key"}
            </span>
          </button>

          {healthError ? (
            <span className="inline-flex items-center gap-1.5 rounded border border-rust/40 bg-rust-soft px-2.5 py-1 text-rust">
              <span className="h-1.5 w-1.5 rounded-full bg-rust" />
              API Offline
            </span>
          ) : health ? (
            <>
              <span className="inline-flex items-center gap-1.5 rounded border border-pine/30 bg-pine-soft px-2.5 py-1 text-pine">
                <span className="h-1.5 w-1.5 rounded-full bg-pine" />
                {health.database.engine === "supabase-postgres"
                  ? "Supabase + pgvector Ready"
                  : "SQLite + Chroma Ready"}
              </span>
              {!health.groq_configured && (
                <span
                  title="Set GROQ_API_KEY in backend/.env to enable live Chat & Roast streaming"
                  className="inline-flex items-center rounded border border-amber-700/30 bg-amber-50 px-2.5 py-1 text-amber-900"
                >
                  GROQ_API_KEY unset
                </span>
              )}
            </>
          ) : (
            <span className="text-ink-muted">Checking backend...</span>
          )}
        </div>
      </div>
    </header>
  );
}
