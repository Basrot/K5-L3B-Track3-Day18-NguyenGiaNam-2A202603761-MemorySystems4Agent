from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_baseline import recalled_profile_fields
from config import LabConfig, load_config
from memory_store import (
    PROFILE_FIELDS,
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_updates,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


def _thread_key(user_id: str, thread_id: str) -> str:
    return f"{len(user_id)}:{user_id}{thread_id}"


def _profile_line(line: str) -> tuple[str, str]:
    key, _, value = line.removeprefix("- ").partition(": ")
    return key, value


class AdvancedAgent:
    """Answer offline using recent messages, compact summaries and persistent profiles."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            # The current user message must remain available in full for the prompt.
            keep_messages=max(1, self.config.compact_keep_messages),
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.thread_compactions: dict[str, int] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return self.thread_compactions.get(thread_id, 0)

    def _remember_profile_updates(self, user_id: str, updates: dict[str, str]) -> None:
        if not updates:
            return

        lines = self.profile_store.read_text(user_id).splitlines()
        current = dict(_profile_line(line) for line in lines)
        changed = {key: value for key, value in updates.items() if current.get(key) != value}
        if not changed:
            return

        lines = [line for line in lines if _profile_line(line)[0] not in changed]
        lines.extend(f"- {key}: {value}" for key, value in changed.items())
        self.profile_store.write_text(user_id, "\n".join(lines) + "\n")

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self._remember_profile_updates(user_id, extract_profile_updates(message))
        thread_key = _thread_key(user_id, thread_id)
        previous_compactions = self.compact_memory.compaction_count(thread_key)
        self.compact_memory.append(thread_key, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(thread_key, "assistant", response)

        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt_tokens
        new_compactions = self.compact_memory.compaction_count(thread_key) - previous_compactions
        self.thread_compactions[thread_id] = self.compaction_count(thread_id) + new_compactions
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(_thread_key(user_id, thread_id))
        profile = self.profile_store.read_text(user_id)
        return (
            estimate_tokens(profile)
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(entry["content"]) for entry in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        fields = recalled_profile_fields(message)
        if not fields:
            return "Mình đã ghi nhận."

        context = self.compact_memory.context(_thread_key(user_id, thread_id))
        facts = {
            key: value
            for key, value in map(_profile_line, context["summary"].splitlines())
            if key in PROFILE_FIELDS and value
        }
        for entry in context["messages"]:
            if entry["role"] == "user":
                facts.update(extract_profile_updates(entry["content"]))
        # The disk profile can contain a correction learned in a different thread.
        for line in self.profile_store.read_text(user_id).splitlines():
            key, value = _profile_line(line)
            if key in PROFILE_FIELDS and value:
                facts[key] = value

        answers = [f"{PROFILE_FIELDS[field]}: {facts[field]}." for field in fields if field in facts]
        return " ".join(answers) or "Mình chưa có thông tin đó trong hồ sơ."

    def _maybe_build_langchain_agent(self):
        """Reserved for the optional live mode."""
        raise NotImplementedError
