import { Check, ExternalLink, Eye, EyeOff, KeyRound, RotateCcw, X } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { GROQ_KEY_URL, useApiKey } from "../context/ApiKeyContext";

export function ApiKeyFallbackBar() {
  const {
    userApiKey,
    setUserApiKey,
    clearUserApiKey,
    panelOpen,
    promptReason,
    closeKeyPanel,
  } = useApiKey();

  const [draft, setDraft] = useState(userApiKey);
  const [visible, setVisible] = useState(false);
  const [savedToast, setSavedToast] = useState(false);

  useEffect(() => {
    setDraft(userApiKey);
  }, [userApiKey]);

  if (!panelOpen) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setUserApiKey(draft);
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 1600);
  };

  return (
    <section
      className={`border-b px-5 py-3.5 ${
        promptReason
          ? "border-rust/40 bg-rust-soft/60"
          : "border-hairline bg-surface-muted/60"
      }`}
    >
      <div className="mx-auto max-w-7xl">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <KeyRound
                className={`h-3.5 w-3.5 shrink-0 ${
                  promptReason ? "text-rust" : "text-ink"
                }`}
              />
              <span className="font-mono text-xs font-semibold text-ink">
                {promptReason
                  ? "Shared API unavailable — paste your own Groq API key to continue"
                  : "Optional Fallback Groq API Key (Bring Your Own Key)"}
              </span>
              <a
                href={GROQ_KEY_URL}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded border border-hairline bg-surface px-2 py-0.5 font-mono text-[11px] font-medium text-pine transition-colors hover:border-pine"
              >
                Generate free Groq API key
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>
            <p className="mt-1 text-xs text-ink-muted">
              {promptReason
                ? `Last API error: ${promptReason.slice(0, 220)}${promptReason.length > 220 ? "…" : ""}`
                : "Not required — the app uses the server's shared free-tier key by default. If you paste your own key, it is stored only in your browser and sent per request."}
            </p>
          </div>

          <button
            type="button"
            onClick={closeKeyPanel}
            title="Close"
            className="rounded border border-hairline bg-surface p-1 text-ink-muted transition-colors hover:border-ink hover:text-ink"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-2.5 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[260px] flex-1">
            <input
              type={visible ? "text" : "password"}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Paste your Groq API key (gsk_...) — optional fallback"
              autoComplete="off"
              className="w-full rounded border border-hairline bg-surface py-1.5 pr-9 pl-3 font-mono text-xs text-ink placeholder:text-ink-muted/60 focus:border-ink focus:outline-none"
            />
            <button
              type="button"
              onClick={() => setVisible((v) => !v)}
              title={visible ? "Hide key" : "Show key"}
              className="absolute top-1/2 right-2.5 -translate-y-1/2 text-ink-muted hover:text-ink"
            >
              {visible ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            </button>
          </div>

          <button
            type="submit"
            disabled={!draft.trim()}
            className="inline-flex items-center gap-1.5 rounded bg-ink px-3.5 py-1.5 font-mono text-xs font-medium text-paper transition-colors hover:bg-ink/90 disabled:opacity-45"
          >
            {savedToast ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                Saved
              </>
            ) : (
              "Use My Key"
            )}
          </button>

          {userApiKey && (
            <button
              type="button"
              onClick={() => {
                clearUserApiKey();
                setDraft("");
              }}
              className="inline-flex items-center gap-1 rounded border border-hairline bg-surface px-3 py-1.5 font-mono text-xs text-ink-muted transition-colors hover:border-rust hover:text-rust"
            >
              <RotateCcw className="h-3 w-3" />
              Reset to Server Key
            </button>
          )}
        </form>
      </div>
    </section>
  );
}
