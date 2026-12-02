from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import PROFILE_FIELDS, estimate_tokens, extract_profile_updates
from vi_text import normalize_text


_RECALL_REQUEST = re.compile(
    r"[?]|\b(?:nhắc lại|nhớ lại|mô tả|tóm tắt|tên gì|ở đâu|nghề gì)\b"
)
_RECALL_FIELDS = {
    "name": r"\btên\b",
    "location": r"\b(?:nơi ở|nơi sống|ở đâu|sống ở|đang sống|đang ở|còn ở|hiện ở)\b",
    "profession": r"\b(?:nghề|nghề nghiệp|công việc|làm gì)\b",
    "response_style": r"\b(?:style|phong cách|kiểu trả lời|cách trả lời|trả lời như thế nào|trả lời ra sao)\b",
    "interests": r"\b(?:mối quan tâm|sở thích|quan tâm đến)\b",
    "favorite_drink": r"\b(?:đồ uống|thức uống|uống gì)\b",
    "favorite_food": r"\b(?:món ăn|ăn gì)\b",
    "pet": r"\b(?:thú cưng|nuôi)\b",
}


def recalled_profile_fields(message: str) -> tuple[str, ...]:
    """Identify the profile fields requested by an offline recall question."""
    query = normalize_text(message).casefold()
    if not _RECALL_REQUEST.search(query):
        return ()
    fields = tuple(field for field, pattern in _RECALL_FIELDS.items() if re.search(pattern, query))
    if fields:
        return fields
    if re.search(r"\b(?:mình là ai|tôi là ai|về mình|về tôi|biết gì về)\b", query):
        return tuple(PROFILE_FIELDS)
    return ()


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    """Answer offline using only the history of the selected thread."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        session = self.sessions.get(thread_id)
        return session.token_usage if session is not None else 0

    def prompt_token_usage(self, thread_id: str) -> int:
        session = self.sessions.get(thread_id)
        return session.prompt_tokens_processed if session is not None else 0

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        user_tokens = estimate_tokens(message)
        # Every earlier message is still in the prompt, including earlier replies.
        prompt_tokens = session.token_usage + user_tokens
        session.messages.append({"role": "user", "content": message})

        fields = recalled_profile_fields(message)
        if fields:
            facts: dict[str, str] = {}
            for entry in session.messages:
                if entry["role"] == "user":
                    facts.update(extract_profile_updates(entry["content"]))
            answers = [f"{PROFILE_FIELDS[field]}: {facts[field]}." for field in fields if field in facts]
            response = " ".join(answers) or "Mình chưa có thông tin đó trong cuộc trò chuyện này."
        else:
            response = "Mình đã ghi nhận."

        session.messages.append({"role": "assistant", "content": response})
        session.token_usage += user_tokens + estimate_tokens(response)
        session.prompt_tokens_processed += prompt_tokens
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _maybe_build_langchain_agent(self):
        """Reserved for the optional live mode."""
        raise NotImplementedError
