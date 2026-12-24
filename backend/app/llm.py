"""Plain-Python Groq LLM client, bounded tool-calling loops, and SSE streaming."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from typing import Any

from groq import Groq

from app.config import settings
from app.schemas import ChatMessage
from app.tools import (
    CHAT_TOOL_SCHEMAS,
    ROAST_TOOL_SCHEMAS,
    ToolExecutionResult,
    execute_chat_tool,
    execute_roast_tool,
)

MAX_HISTORY_TURNS = 6
MAX_HISTORY_TURN_CHARS = 800
MAX_LOOP_CHARS = 11_000
MAX_SYNTHESIS_BUDGET = 7_500
MAX_OUTPUT_TOKENS = 1_400

INTENSITY_GUIDE = {
    "Mild": (
        "Tone: Mild — warm, playful, lighthearted code-review banter. "
        "Keep jokes gentle and constructive while referencing real commit stats."
    ),
    "Medium": (
        "Tone: Medium — sharp, witty engineering-culture roast. "
        "Call out questionable git discipline directly using exact stats, SHAs, and commit messages."
    ),
    "Brutal": (
        "Tone: Brutal — unfiltered, razor-sharp staff-engineer roast of git hygiene and workflow chaos. "
        "Be merciless about the git habits, mega-diffs, and 3am commits, backed by exact evidence."
    ),
}


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Format an event name and JSON payload as a Server-Sent Events frame."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _get_groq_client(api_key_override: str | None = None) -> Groq | None:
    custom = (api_key_override or "").strip()
    if custom:
        return Groq(api_key=custom)
    api_key = (os.getenv("GROQ_API_KEY") or settings.groq_api_key or "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        return None
    return Groq(api_key=api_key)


def _safe_parse_json(raw: str) -> dict[str, Any]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _stream_groq_turn(
    client: Groq,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None,
    temperature: float,
) -> Iterator[tuple[str, dict[str, Any]] | tuple[str, str, list[dict[str, Any]]]]:
    """Stream one Groq completion turn, yielding token events then a final summary tuple."""
    kwargs: dict[str, Any] = {
        "model": settings.groq_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "stream": True,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    stream = client.chat.completions.create(**kwargs)

    text_parts: list[str] = []
    tool_calls_acc: dict[int, dict[str, Any]] = {}

    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta is None:
            continue

        content = getattr(delta, "content", None)
        if content:
            text_parts.append(content)
            yield ("token", {"content": content})

        delta_tool_calls = getattr(delta, "tool_calls", None)
        if delta_tool_calls:
            for tc in delta_tool_calls:
                idx = int(getattr(tc, "index", 0) or 0)
                entry = tool_calls_acc.setdefault(
                    idx,
                    {
                        "id": "",
                        "type": "function",
                        "function": {"name": "", "arguments": ""},
                    },
                )
                if getattr(tc, "id", None):
                    entry["id"] = tc.id
                fn = getattr(tc, "function", None)
                if fn is not None:
                    if getattr(fn, "name", None):
                        entry["function"]["name"] += fn.name
                    if getattr(fn, "arguments", None):
                        entry["function"]["arguments"] += fn.arguments

    ordered_tool_calls = [tool_calls_acc[idx] for idx in sorted(tool_calls_acc)]
    for pos, tc in enumerate(ordered_tool_calls):
        if not tc["id"]:
            tc["id"] = f"call_{pos}"

    yield ("_turn_end", "".join(text_parts), ordered_tool_calls)


def _message_chars(messages: list[dict[str, Any]]) -> int:
    return sum(len(str(m.get("content") or "")) for m in messages)


def _compact_loop_messages(
    messages: list[dict[str, Any]],
    max_chars: int = MAX_LOOP_CHARS,
) -> None:
    """Trim oldest tool outputs in-place so multi-step loops stay under Groq's 8K TPM cap."""
    if _message_chars(messages) <= max_chars:
        return

    tool_indices = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    for cap in (800, 350):
        for idx in tool_indices[:-1]:
            if _message_chars(messages) <= max_chars:
                return
            content = str(messages[idx].get("content") or "")
            if len(content) > cap:
                messages[idx]["content"] = content[:cap] + "... [truncated]"

    if _message_chars(messages) > max_chars and tool_indices:
        last_idx = tool_indices[-1]
        content = str(messages[last_idx].get("content") or "")
        if len(content) > 3_500:
            messages[last_idx]["content"] = content[:3_500] + "... [truncated]"


def _build_synthesis_messages(
    messages: list[dict[str, Any]],
    budget: int = MAX_SYNTHESIS_BUDGET,
) -> list[dict[str, Any]]:
    """Flatten tool_calls/tool messages into plain evidence so tools=None synthesis never emits a tool call."""
    clean: list[dict[str, Any]] = []
    evidence: list[str] = []

    for msg in messages:
        role = msg.get("role")
        if role == "tool":
            content = str(msg.get("content") or "").strip()
            if content:
                evidence.append(content)
        elif role == "assistant" and msg.get("tool_calls"):
            continue
        elif role == "system" and "Tool call validation failed" in str(msg.get("content") or ""):
            continue
        else:
            clean.append({"role": role, "content": msg.get("content") or ""})

    if evidence:
        trimmed: list[str] = []
        remaining = budget
        for item in reversed(evidence):
            snippet = item[:3_500]
            if remaining - len(snippet) < 0 and trimmed:
                break
            trimmed.append(snippet)
            remaining -= len(snippet)
        evidence_block = "\n\n---\n\n".join(reversed(trimmed))
        clean.append(
            {
                "role": "user",
                "content": (
                    "Here is the repository evidence retrieved from the tools:\n\n"
                    f"{evidence_block}\n\n"
                    "Provide a clear, accurate final answer grounded in this evidence. "
                    "Do not call any tools."
                ),
            }
        )
    return clean


def _run_bounded_agent_events(
    *,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    max_steps: int,
    tool_executor: Callable[[str, dict[str, Any]], ToolExecutionResult],
    temperature: float,
    emit_citations: bool = False,
    api_key: str | None = None,
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Run a bounded plain-Python Groq tool-calling loop and yield (event, data) pairs."""
    client = _get_groq_client(api_key)
    if client is None:
        yield (
            "error",
            {
                "message": "No Groq API key configured. Paste your own Groq API key or set GROQ_API_KEY in backend/.env.",
                "needs_api_key": True,
            },
        )
        return

    collected_citations: list[dict[str, Any]] = []
    seen_citations: set[tuple[str, int, int]] = set()
    needs_final_synthesis = False
    tool_results_count = 0
    validation_retries = 0

    synthesis_budget = MAX_SYNTHESIS_BUDGET

    try:
        for step in range(1, max_steps + 1):
            assistant_text = ""
            tool_calls: list[dict[str, Any]] = []
            _compact_loop_messages(messages)

            try:
                for item in _stream_groq_turn(
                    client,
                    messages,
                    tools=tools,
                    temperature=temperature,
                ):
                    if item[0] == "_turn_end":
                        assistant_text = item[1]
                        tool_calls = item[2]
                    else:
                        yield (item[0], item[1])
            except Exception as turn_exc:
                err_lower = str(turn_exc).lower()
                is_size_err = (
                    "request too large" in err_lower
                    or "413" in err_lower
                    or "rate_limit_exceeded" in err_lower
                )
                if is_size_err and tool_results_count > 0:
                    synthesis_budget = 4_500
                    needs_final_synthesis = True
                    break

                is_tool_schema_err = (
                    "tool call validation failed" in err_lower
                    or "tool_use_failed" in err_lower
                    or "tool choice is none" in err_lower
                )
                if not is_tool_schema_err:
                    raise
                validation_retries += 1
                if step < max_steps and validation_retries <= 2:
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                f"Tool call validation failed ({turn_exc}). "
                                "Use only exact tool names from the schema with all required JSON parameters, "
                                "or respond directly using already-retrieved data."
                            ),
                        }
                    )
                    continue
                if tool_results_count > 0:
                    needs_final_synthesis = True
                    break
                raise

            if not tool_calls:
                needs_final_synthesis = False
                break

            needs_final_synthesis = True
            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_text or None,
                    "tool_calls": tool_calls,
                }
            )

            for tc in tool_calls:
                tool_name = tc["function"]["name"]
                parsed_args = _safe_parse_json(tc["function"]["arguments"])

                yield (
                    "tool_call",
                    {
                        "step": step,
                        "tool": tool_name,
                        "arguments": parsed_args,
                        "status": "running",
                    },
                )

                result = tool_executor(tool_name, parsed_args)
                tool_results_count += 1

                for citation in result.citations:
                    key = (
                        citation["file_path"],
                        int(citation["start_line"]),
                        int(citation["end_line"]),
                    )
                    if key not in seen_citations:
                        seen_citations.add(key)
                        collected_citations.append(citation)

                yield (
                    "tool_call",
                    {
                        "step": step,
                        "tool": tool_name,
                        "arguments": parsed_args,
                        "status": "completed",
                    },
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result.content,
                    }
                )

        if needs_final_synthesis:
            synthesis_messages = _build_synthesis_messages(
                messages, budget=synthesis_budget
            )
            for item in _stream_groq_turn(
                client,
                synthesis_messages,
                tools=None,
                temperature=temperature,
            ):
                if item[0] != "_turn_end":
                    yield (item[0], item[1])

    except Exception as exc:
        yield (
            "error",
            {
                "message": f"LLM streaming failed: {exc}",
                "needs_api_key": True,
            },
        )
        return

    if emit_citations and collected_citations:
        yield ("citations", {"citations": collected_citations})

    yield ("done", {"status": "ok"})


def _run_bounded_agent_stream(**kwargs: Any) -> Iterator[str]:
    """Serialize (event, data) tuples from _run_bounded_agent_events into SSE frames."""
    for event, data in _run_bounded_agent_events(**kwargs):
        yield format_sse(event, data)


def build_chat_messages(
    repo: dict[str, Any],
    user_message: str,
    history: list[ChatMessage],
) -> list[dict[str, Any]]:
    """Build initial messages for grounded codebase Q&A."""
    system_prompt = (
        f"You are RepoRoast Code Assistant analyzing the GitHub repository "
        f"{repo['owner']}/{repo['name']} ({repo['url']}, default branch: {repo['default_branch']}).\n\n"
        "Instructions:\n"
        "- Always inspect the repository using tools before answering technical questions.\n"
        "- Use `get_repo_overview` for architecture, structure, setup, or 'explain this codebase' questions.\n"
        "- Use `search_code` to inspect implementation details, symbols, and exact files.\n"
        "- Use `search_commits`, `get_file_history`, and `get_file_hotspots` for git history and churn questions.\n"
        "- Keep tool calls focused (1-2 calls when sufficient) and always supply required parameters (`query` for searches, `file_path` for history).\n"
        "- Ground every claim in tool outputs. Never invent file paths, symbols, or line numbers; "
        "clickable GitHub citations are attached automatically from your `search_code` results.\n"
        "- Keep answers clear, concise, and formatted in Markdown."
    )

    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in history[-MAX_HISTORY_TURNS:]:
        messages.append(
            {"role": turn.role, "content": turn.content[:MAX_HISTORY_TURN_CHARS]}
        )
    messages.append({"role": "user", "content": user_message})
    return messages


def build_roast_messages(
    repo: dict[str, Any],
    *,
    intensity: str,
    anonymise: bool,
) -> list[dict[str, Any]]:
    """Build initial messages for the agentic git-habit roast."""
    intensity_instruction = INTENSITY_GUIDE.get(intensity, INTENSITY_GUIDE["Medium"])
    anonymise_instruction = (
        "Anonymisation is ON: refer to contributors strictly by the masked aliases returned by the tools (e.g., Dev A, Dev B). Never guess real names."
        if anonymise
        else "Anonymisation is OFF: use the contributor names returned by the tools."
    )

    system_prompt = (
        f"You are RepoRoast, an engineering analytics roaster analyzing real git data for "
        f"{repo['owner']}/{repo['name']} ({repo['url']}).\n\n"
        f"{intensity_instruction}\n"
        f"{anonymise_instruction}\n\n"
        "STRICT SAFETY GUARDRAIL:\n"
        "- Roast WORK HABITS ONLY: commit timing (late nights, weekends), commit message quality, diff sizes, and file churn.\n"
        "- NEVER mention or roast personal attributes, identity, demographics, or anything outside git commit behavior.\n\n"
        "Workflow:\n"
        "1. Call the exact git analytics tools (`get_commit_stats`, `find_bad_messages`, `get_late_night_commits`, `get_big_commits`, `get_file_hotspots`) to gather concrete facts.\n"
        "2. Write an entertaining, data-backed Markdown roast citing exact numbers, commit SHAs, commit messages, and hotspot files.\n"
        "3. Include a dedicated `## Work-Habit Awards` section handing out 3 to 5 specific awards to contributors based on the real metrics."
    )

    user_prompt = (
        f"Analyze the git history of {repo['owner']}/{repo['name']} at {intensity} intensity "
        f"and deliver the team roast plus per-person work-habit awards."
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def stream_chat_events(
    repo: dict[str, Any],
    user_message: str,
    history: list[ChatMessage],
    *,
    api_key: str | None = None,
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield structured (event, data) tuples for Chat Mode (used by SSE & WebSockets)."""
    messages = build_chat_messages(repo, user_message, history)
    return _run_bounded_agent_events(
        messages=messages,
        tools=CHAT_TOOL_SCHEMAS,
        max_steps=settings.max_chat_steps,
        tool_executor=lambda name, args: execute_chat_tool(repo, name, args),
        temperature=0.2,
        emit_citations=True,
        api_key=api_key,
    )


def stream_chat_response(
    repo: dict[str, Any],
    user_message: str,
    history: list[ChatMessage],
    *,
    api_key: str | None = None,
) -> Iterator[str]:
    """Stream SSE frames for Chat Mode with Python-verified GitHub citations."""
    messages = build_chat_messages(repo, user_message, history)
    return _run_bounded_agent_stream(
        messages=messages,
        tools=CHAT_TOOL_SCHEMAS,
        max_steps=settings.max_chat_steps,
        tool_executor=lambda name, args: execute_chat_tool(repo, name, args),
        temperature=0.2,
        emit_citations=True,
        api_key=api_key,
    )


def stream_roast_response(
    repo: dict[str, Any],
    *,
    intensity: str,
    anonymise: bool,
    api_key: str | None = None,
) -> Iterator[str]:
    """Stream SSE frames for Roast Mode using real git-habit tool calls."""
    messages = build_roast_messages(repo, intensity=intensity, anonymise=anonymise)
    return _run_bounded_agent_stream(
        messages=messages,
        tools=ROAST_TOOL_SCHEMAS,
        max_steps=settings.max_roast_steps,
        tool_executor=lambda name, args: execute_roast_tool(
            repo, name, args, anonymise=anonymise
        ),
        temperature=0.7,
        emit_citations=False,
        api_key=api_key,
    )
