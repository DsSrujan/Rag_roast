import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { buildRoomWsUrl, getRoomDetail } from "../api/client";
import { useApiKey } from "./ApiKeyContext";
import type {
  RoomDetail,
  RoomMessage,
  RoomWsInboundEvent,
  ToolCallEvent,
} from "../types/api";

const NAME_STORAGE_KEY = "reporoast_display_name";

export interface ActiveAiStream {
  streamId: string;
  triggeredBy: string;
  content: string;
  toolCalls: ToolCallEvent[];
  error: string | null;
}

interface RoomContextValue {
  activeRoomId: string | null;
  room: RoomDetail | null;
  loading: boolean;
  loadError: string | null;
  displayName: string;
  messages: RoomMessage[];
  participants: string[];
  wsStatus: "idle" | "connecting" | "connected" | "disconnected";
  activeAi: ActiveAiStream | null;
  unreadCount: number;
  enterRoom: (roomId: string) => void;
  setDisplayName: (name: string) => void;
  sendRoomChat: (content: string, askAi: boolean) => void;
  leaveRoom: () => void;
  clearUnread: () => void;
}

const RoomContext = createContext<RoomContextValue | null>(null);

interface RoomProviderProps {
  children: ReactNode;
  onRepoMatched?: (repoId: number) => void;
  isViewingRoomRoute: boolean;
}

export function RoomProvider({
  children,
  onRepoMatched,
  isViewingRoomRoute,
}: RoomProviderProps) {
  const [activeRoomId, setActiveRoomId] = useState<string | null>(null);
  const [room, setRoom] = useState<RoomDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [displayName, setDisplayNameState] = useState<string>(() => {
    return sessionStorage.getItem(NAME_STORAGE_KEY) ?? "";
  });
  const [messages, setMessages] = useState<RoomMessage[]>([]);
  const [participants, setParticipants] = useState<string[]>([]);
  const [wsStatus, setWsStatus] = useState<
    "idle" | "connecting" | "connected" | "disconnected"
  >("idle");
  const [activeAi, setActiveAi] = useState<ActiveAiStream | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);

  const wsRef = useRef<WebSocket | null>(null);
  const { userApiKey, openKeyPanel } = useApiKey();
  const openKeyPanelRef = useRef(openKeyPanel);
  openKeyPanelRef.current = openKeyPanel;
  const userApiKeyRef = useRef(userApiKey);
  userApiKeyRef.current = userApiKey;
  const isViewingRoomRef = useRef(isViewingRoomRoute);
  isViewingRoomRef.current = isViewingRoomRoute;

  const onRepoMatchedRef = useRef(onRepoMatched);
  onRepoMatchedRef.current = onRepoMatched;

  useEffect(() => {
    if (isViewingRoomRoute) {
      setUnreadCount(0);
    }
  }, [isViewingRoomRoute]);

  const enterRoom = useCallback(
    (roomId: string) => {
      if (!roomId) return;
      if (activeRoomId === roomId && (room || loading)) {
        setUnreadCount(0);
        return;
      }
      setActiveRoomId(roomId);
      setRoom(null);
      setMessages([]);
      setParticipants([]);
      setActiveAi(null);
      setLoadError(null);
      setUnreadCount(0);
    },
    [activeRoomId, room, loading]
  );

  useEffect(() => {
    if (!activeRoomId) {
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setLoadError(null);

    getRoomDetail(activeRoomId)
      .then((detail) => {
        if (!active) return;
        setRoom(detail);
        setMessages(detail.messages);
        onRepoMatchedRef.current?.(detail.repo_id);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err instanceof Error ? err.message : "Failed to load room");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [activeRoomId]);

  useEffect(() => {
    if (!activeRoomId || !room || !displayName.trim()) {
      setWsStatus("idle");
      return;
    }

    setWsStatus("connecting");
    const ws = new WebSocket(buildRoomWsUrl(activeRoomId, displayName.trim()));
    wsRef.current = ws;

    ws.onopen = () => {
      setWsStatus("connected");
    };

    ws.onclose = () => {
      setWsStatus("disconnected");
      if (wsRef.current === ws) {
        wsRef.current = null;
      }
    };

    ws.onerror = () => {
      setWsStatus("disconnected");
    };

    ws.onmessage = (event) => {
      let data: RoomWsInboundEvent;
      try {
        data = JSON.parse(event.data as string) as RoomWsInboundEvent;
      } catch {
        return;
      }

      switch (data.type) {
        case "presence":
          setParticipants(data.participants);
          break;

        case "message":
          setMessages((prev) =>
            prev.some((m) => m.id === data.message.id) ? prev : [...prev, data.message]
          );
          if (!isViewingRoomRef.current) {
            setUnreadCount((c) => c + 1);
          }
          break;

        case "ai_start":
          setActiveAi({
            streamId: data.stream_id,
            triggeredBy: data.triggered_by,
            content: "",
            toolCalls: [],
            error: null,
          });
          break;

        case "ai_tool_call":
          setActiveAi((prev) => {
            if (!prev || prev.streamId !== data.stream_id) return prev;
            const tc: ToolCallEvent = {
              step: data.step,
              tool: data.tool,
              arguments: data.arguments,
              status: data.status,
            };
            if (tc.status === "completed") {
              const idx = prev.toolCalls.findIndex(
                (item) =>
                  item.step === tc.step &&
                  item.tool === tc.tool &&
                  item.status === "running"
              );
              if (idx >= 0) {
                const updated = [...prev.toolCalls];
                updated[idx] = tc;
                return { ...prev, toolCalls: updated };
              }
            }
            return { ...prev, toolCalls: [...prev.toolCalls, tc] };
          });
          break;

        case "ai_token":
          setActiveAi((prev) => {
            if (!prev || prev.streamId !== data.stream_id) return prev;
            return { ...prev, content: prev.content + data.content };
          });
          break;

        case "ai_done":
          setMessages((prev) =>
            prev.some((m) => m.id === data.message.id) ? prev : [...prev, data.message]
          );
          setActiveAi((prev) =>
            prev && prev.streamId === data.stream_id ? null : prev
          );
          if (!isViewingRoomRef.current) {
            setUnreadCount((c) => c + 1);
          }
          break;

        case "ai_error":
          setActiveAi((prev) =>
            prev && prev.streamId === data.stream_id
              ? { ...prev, error: data.message }
              : {
                  streamId: data.stream_id,
                  triggeredBy: "Room",
                  content: "",
                  toolCalls: [],
                  error: data.message,
                }
          );
          if (data.needs_api_key ?? true) {
            openKeyPanelRef.current(data.message);
          }
          break;
      }
    };

    return () => {
      ws.close();
      if (wsRef.current === ws) {
        wsRef.current = null;
      }
    };
  }, [activeRoomId, room?.id, displayName]);

  const setDisplayName = useCallback((name: string) => {
    const cleaned = name.trim().slice(0, 40);
    if (!cleaned) {
      sessionStorage.removeItem(NAME_STORAGE_KEY);
      setDisplayNameState("");
      return;
    }
    sessionStorage.setItem(NAME_STORAGE_KEY, cleaned);
    setDisplayNameState(cleaned);
  }, []);

  const sendRoomChat = useCallback((content: string, askAi: boolean) => {
    const trimmed = content.trim();
    const ws = wsRef.current;
    if (!trimmed || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(
      JSON.stringify({
        type: "chat",
        content: trimmed,
        ask_ai: askAi,
        ...(userApiKeyRef.current ? { api_key: userApiKeyRef.current } : {}),
      })
    );
  }, []);

  const leaveRoom = useCallback(() => {
    wsRef.current?.close();
    wsRef.current = null;
    setActiveRoomId(null);
    setRoom(null);
    setMessages([]);
    setParticipants([]);
    setActiveAi(null);
    setWsStatus("idle");
    setUnreadCount(0);
  }, []);

  const clearUnread = useCallback(() => {
    setUnreadCount(0);
  }, []);

  return (
    <RoomContext.Provider
      value={{
        activeRoomId,
        room,
        loading,
        loadError,
        displayName,
        messages,
        participants,
        wsStatus,
        activeAi,
        unreadCount,
        enterRoom,
        setDisplayName,
        sendRoomChat,
        leaveRoom,
        clearUnread,
      }}
    >
      {children}
    </RoomContext.Provider>
  );
}

export function useRoomSession(): RoomContextValue {
  const ctx = useContext(RoomContext);
  if (!ctx) {
    throw new Error("useRoomSession must be used inside RoomProvider");
  }
  return ctx;
}
