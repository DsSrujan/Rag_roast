import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import {
  deleteRepo,
  fetchHealth,
  getRepoDetail,
  ingestRepo,
  listRepos,
} from "./api/client";
import { ApiKeyFallbackBar } from "./components/ApiKeyFallbackBar";
import { RepoIntakeBar } from "./components/RepoIntakeBar";
import { TopNav } from "./components/TopNav";
import { ApiKeyProvider } from "./context/ApiKeyContext";
import { RoomProvider } from "./context/RoomContext";
import { ChatPage } from "./pages/ChatPage";
import { RoastPage } from "./pages/RoastPage";
import { RoomPage } from "./pages/RoomPage";
import type {
  ChatThreadMessage,
  HealthResponse,
  RepoDetail,
  RepoSummary,
  RoastSessionState,
} from "./types/api";

const DEFAULT_ROAST_STATE: RoastSessionState = {
  intensity: "Medium",
  anonymise: false,
  content: "",
  toolCalls: [],
  error: null,
  streaming: false,
};

const STORAGE_KEY = "reporoast_selected_repo_id";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [repos, setRepos] = useState<RepoSummary[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<number | null>(() => {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const [repoDetail, setRepoDetail] = useState<RepoDetail | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [intakeError, setIntakeError] = useState<string | null>(null);
  const [chatByRepo, setChatByRepo] = useState<Record<number, ChatThreadMessage[]>>({});
  const [roastByRepo, setRoastByRepo] = useState<Record<number, RoastSessionState>>({});

  const updateRepoMessages = useCallback(
    (
      repoId: number,
      updater: (prev: ChatThreadMessage[]) => ChatThreadMessage[]
    ) => {
      setChatByRepo((prev) => ({
        ...prev,
        [repoId]: updater(prev[repoId] ?? []),
      }));
    },
    []
  );

  const updateRepoRoast = useCallback(
    (
      repoId: number,
      updater: (prev: RoastSessionState) => RoastSessionState
    ) => {
      setRoastByRepo((prev) => ({
        ...prev,
        [repoId]: updater(prev[repoId] ?? DEFAULT_ROAST_STATE),
      }));
    },
    []
  );

  const loadRepos = useCallback(async () => {
    try {
      const items = await listRepos();
      setRepos(items);
      setSelectedRepoId((prev) => {
        if (prev && items.some((item) => item.id === prev)) {
          return prev;
        }
        return items[0]?.id ?? null;
      });
    } catch (err) {
      setIntakeError(err instanceof Error ? err.message : "Failed to load repositories");
    }
  }, []);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (!active) return;
        setHealth(res);
        setHealthError(null);
      })
      .catch((err) => {
        if (!active) return;
        setHealthError(err instanceof Error ? err.message : "Backend unreachable");
      });
    void loadRepos();
    return () => {
      active = false;
    };
  }, [loadRepos]);

  useEffect(() => {
    if (selectedRepoId === null) {
      localStorage.removeItem(STORAGE_KEY);
      setRepoDetail(null);
      return;
    }
    localStorage.setItem(STORAGE_KEY, String(selectedRepoId));
    let active = true;
    getRepoDetail(selectedRepoId)
      .then((detail) => {
        if (active) setRepoDetail(detail);
      })
      .catch(() => {
        if (active) setRepoDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedRepoId]);

  const handleIngestRepo = async (url: string) => {
    setIngesting(true);
    setIntakeError(null);
    try {
      const created = await ingestRepo(url);
      await loadRepos();
      setSelectedRepoId(created.id);
    } catch (err) {
      setIntakeError(err instanceof Error ? err.message : "Ingestion failed");
    } finally {
      setIngesting(false);
    }
  };

  const handleDeleteRepo = async (repoId: number) => {
    setIntakeError(null);
    try {
      await deleteRepo(repoId);
      const remaining = repos.filter((r) => r.id !== repoId);
      setRepos(remaining);
      if (selectedRepoId === repoId) {
        setSelectedRepoId(remaining[0]?.id ?? null);
      }
    } catch (err) {
      setIntakeError(err instanceof Error ? err.message : "Failed to delete repository");
    }
  };

  const selectedRepo = repos.find((r) => r.id === selectedRepoId) ?? null;

  return (
    <BrowserRouter>
      <AppRouterShell
        health={health}
        healthError={healthError}
        repos={repos}
        selectedRepoId={selectedRepoId}
        selectedRepo={selectedRepo}
        repoDetail={repoDetail}
        ingesting={ingesting}
        intakeError={intakeError}
        chatByRepo={chatByRepo}
        roastByRepo={roastByRepo}
        onSelectRepo={setSelectedRepoId}
        onIngestRepo={handleIngestRepo}
        onDeleteRepo={handleDeleteRepo}
        onUpdateMessages={updateRepoMessages}
        onUpdateRoast={updateRepoRoast}
      />
    </BrowserRouter>
  );
}

interface AppLayoutProps {
  health: HealthResponse | null;
  healthError: string | null;
  repos: RepoSummary[];
  selectedRepoId: number | null;
  selectedRepo: RepoSummary | null;
  repoDetail: RepoDetail | null;
  ingesting: boolean;
  intakeError: string | null;
  chatByRepo: Record<number, ChatThreadMessage[]>;
  roastByRepo: Record<number, RoastSessionState>;
  onSelectRepo: (id: number) => void;
  onIngestRepo: (url: string) => Promise<void>;
  onDeleteRepo: (id: number) => Promise<void>;
  onUpdateMessages: (
    repoId: number,
    updater: (prev: ChatThreadMessage[]) => ChatThreadMessage[]
  ) => void;
  onUpdateRoast: (
    repoId: number,
    updater: (prev: RoastSessionState) => RoastSessionState
  ) => void;
}

function AppRouterShell(props: AppLayoutProps) {
  const location = useLocation();
  const isRoomRoute = location.pathname.startsWith("/room/");

  return (
    <ApiKeyProvider>
      <RoomProvider
        onRepoMatched={props.onSelectRepo}
        isViewingRoomRoute={isRoomRoute}
      >
        <AppLayout {...props} isRoomRoute={isRoomRoute} />
      </RoomProvider>
    </ApiKeyProvider>
  );
}

function AppLayout({
  health,
  healthError,
  repos,
  selectedRepoId,
  selectedRepo,
  repoDetail,
  ingesting,
  intakeError,
  chatByRepo,
  roastByRepo,
  onSelectRepo,
  onIngestRepo,
  onDeleteRepo,
  onUpdateMessages,
  onUpdateRoast,
  isRoomRoute,
}: AppLayoutProps & { isRoomRoute: boolean }) {
  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <TopNav health={health} healthError={healthError} />
      <ApiKeyFallbackBar />
      {!isRoomRoute && (
        <RepoIntakeBar
          repos={repos}
          selectedRepoId={selectedRepoId}
          ingesting={ingesting}
          error={intakeError}
          onSelectRepo={onSelectRepo}
          onIngestRepo={onIngestRepo}
          onDeleteRepo={onDeleteRepo}
        />
      )}
      <main className="flex-1">
        <Routes>
          <Route
            path="/"
            element={
              <ChatPage
                repo={selectedRepo}
                repoDetail={repoDetail}
                messages={selectedRepo ? (chatByRepo[selectedRepo.id] ?? []) : []}
                onUpdateMessages={onUpdateMessages}
              />
            }
          />
          <Route
            path="/roast"
            element={
              <RoastPage
                repo={selectedRepo}
                roastState={
                  selectedRepo
                    ? (roastByRepo[selectedRepo.id] ?? DEFAULT_ROAST_STATE)
                    : DEFAULT_ROAST_STATE
                }
                onUpdateRoast={onUpdateRoast}
              />
            }
          />
          <Route path="/room/:roomId" element={<RoomPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default App;
