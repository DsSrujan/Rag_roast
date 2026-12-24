import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useState,
} from "react";

const USER_GROQ_KEY_STORAGE = "reporoast_user_groq_key";
export const GROQ_KEY_URL = "https://console.groq.com/keys";

interface ApiKeyContextValue {
  userApiKey: string;
  setUserApiKey: (key: string) => void;
  clearUserApiKey: () => void;
  panelOpen: boolean;
  promptReason: string | null;
  openKeyPanel: (reason?: string) => void;
  closeKeyPanel: () => void;
  toggleKeyPanel: () => void;
}

const ApiKeyContext = createContext<ApiKeyContextValue | null>(null);

export function ApiKeyProvider({ children }: { children: ReactNode }) {
  const [userApiKey, setUserApiKeyState] = useState<string>(() => {
    return localStorage.getItem(USER_GROQ_KEY_STORAGE) ?? "";
  });
  const [panelOpen, setPanelOpen] = useState(false);
  const [promptReason, setPromptReason] = useState<string | null>(null);

  const setUserApiKey = useCallback((rawKey: string) => {
    const cleaned = rawKey.trim();
    if (!cleaned) {
      localStorage.removeItem(USER_GROQ_KEY_STORAGE);
      setUserApiKeyState("");
      return;
    }
    localStorage.setItem(USER_GROQ_KEY_STORAGE, cleaned);
    setUserApiKeyState(cleaned);
    setPromptReason(null);
  }, []);

  const clearUserApiKey = useCallback(() => {
    localStorage.removeItem(USER_GROQ_KEY_STORAGE);
    setUserApiKeyState("");
  }, []);

  const openKeyPanel = useCallback((reason?: string) => {
    if (reason) setPromptReason(reason);
    setPanelOpen(true);
  }, []);

  const closeKeyPanel = useCallback(() => {
    setPanelOpen(false);
    setPromptReason(null);
  }, []);

  const toggleKeyPanel = useCallback(() => {
    setPanelOpen((prev) => {
      if (prev) setPromptReason(null);
      return !prev;
    });
  }, []);

  return (
    <ApiKeyContext.Provider
      value={{
        userApiKey,
        setUserApiKey,
        clearUserApiKey,
        panelOpen,
        promptReason,
        openKeyPanel,
        closeKeyPanel,
        toggleKeyPanel,
      }}
    >
      {children}
    </ApiKeyContext.Provider>
  );
}

export function useApiKey(): ApiKeyContextValue {
  const ctx = useContext(ApiKeyContext);
  if (!ctx) {
    throw new Error("useApiKey must be used inside ApiKeyProvider");
  }
  return ctx;
}
