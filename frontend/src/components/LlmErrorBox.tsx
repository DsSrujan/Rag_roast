import { AlertCircle, ExternalLink, KeyRound } from "lucide-react";
import { GROQ_KEY_URL, useApiKey } from "../context/ApiKeyContext";

interface LlmErrorBoxProps {
  message: string;
}

export function LlmErrorBox({ message }: LlmErrorBoxProps) {
  const { openKeyPanel, userApiKey } = useApiKey();

  return (
    <div className="rounded border border-rust/40 bg-rust-soft px-3.5 py-2.5 text-xs text-rust">
      <div className="flex items-start gap-2">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        <span className="break-words">{message}</span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-rust/20 pt-2">
        <button
          type="button"
          onClick={() => openKeyPanel(message)}
          className="inline-flex items-center gap-1.5 rounded border border-rust bg-surface px-2.5 py-1 font-mono text-[11px] font-medium text-rust transition-colors hover:bg-rust hover:text-white"
        >
          <KeyRound className="h-3 w-3" />
          {userApiKey ? "Update Your Groq API Key" : "Paste Your Own Groq API Key"}
        </button>
        <a
          href={GROQ_KEY_URL}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-ink underline decoration-hairline underline-offset-2 hover:text-rust"
        >
          Get a free key at console.groq.com/keys
          <ExternalLink className="h-3 w-3" />
        </a>
      </div>
    </div>
  );
}
