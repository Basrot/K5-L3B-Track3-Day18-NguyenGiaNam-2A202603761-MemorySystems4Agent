from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from vi_text import split_sentences

# Stable profile fields shared by extraction and compaction.
PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Estimate one token per four characters, rounded up."""
    length = len(text.strip())
    return (length + 3) // 4


@dataclass
class UserProfileStore:
    """Store a separate UTF-8 User.md for each user."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        root = self.root_dir.resolve()
        user_key = "u-" + user_id.encode("utf-8").hex()
        path = root / user_key / "User.md"
        if not path.resolve().is_relative_to(root):
            raise ValueError("Profile path is outside the profile directory")
        return path

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        try:
            return path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        current = self.read_text(user_id)
        if not search_text or search_text not in current:
            return False
        self.write_text(user_id, current.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        try:
            return path.stat().st_size
        except FileNotFoundError:
            return 0


_SPEAKER = r"(?:mình|tôi|tớ|em)"
_CURRENT_MARKER = r"(?:bây giờ|giờ|hiện tại|hiện nay|hiện|vẫn|đang)\s+"
_CURRENT = rf"(?:{_CURRENT_MARKER})*"
_PRESENT_SUBJECT = rf"(?:{_CURRENT}{_SPEAKER}\s+{_CURRENT}|(?:{_CURRENT_MARKER})+)"
_CLAUSE_START = r"(?:^|[,;:]\s*|\bnhưng\s+|\bnhớ là\s+|\bvà\s+(?=(?:đang|hiện)\s))"
_FACT_OPENERS = {
    "name": rf"(?:{_SPEAKER}\s+tên\s+(?:là\s+)?|tên\s+{_SPEAKER}\s+là\s+)",
    "location": (
        rf"(?:{_PRESENT_SUBJECT}(?:chuyển (?:sang|đến|về)\s+)?"
        r"(?:sống ở|sinh sống (?:ở|tại)|định cư (?:ở|tại)|ở)\s+"
        r"|nơi (?:ở|sống)(?: hiện tại)?(?: của (?:mình|tôi|tớ|em))?\s+là\s+"
        r"|nơi ở (?:đã )?(?:cập nhật|chuyển) từ .+? sang\s+)"
    ),
    "profession": (
        rf"(?:{_PRESENT_SUBJECT}(?:làm(?: nghề)?|chuyển sang(?: làm)?)\s+"
        rf"|(?:nghề(?: nghiệp)?|công việc)(?: hiện tại| mới)?(?: của {_SPEAKER})?"
        r"\s+(?:thì\s+)?(?:vẫn\s+)?là\s+)"
    ),
    "response_style": (
        rf"(?:(?:{_SPEAKER}\s+)?(?:vẫn\s+)?muốn\s+(?:bạn\s+)?"
        r"(?:câu trả lời|style trả lời|phong cách trả lời|trả lời)\s+"
        r"|(?:hãy|ưu tiên)\s+trả lời\s+|(?:style|phong cách) trả lời\s+(?:là\s+)?)"
    ),
    "interests": rf"{_SPEAKER}\s+(?:vẫn\s+|đang\s+)?(?:thích|quan tâm(?: nhiều)? (?:đến|tới))\s+",
    "favorite_drink": rf"(?:đồ uống|thức uống) yêu thích(?: của {_SPEAKER})?\s+là\s+",
    "favorite_food": rf"món ăn yêu thích(?: của {_SPEAKER})?\s+là\s+",
    "pet": rf"{_SPEAKER}\s+(?:đang\s+)?nuôi\s+",
}
_FACT_PATTERNS = {
    field: re.compile(_CLAUSE_START + opener, re.IGNORECASE)
    for field, opener in _FACT_OPENERS.items()
}
_VALUE_END = re.compile(
    r"\s+(?:chứ không|nhưng|dù|để|vì|và đang|và hiện|và mình)\b", re.IGNORECASE
)
_QUESTION = re.compile(r"\b(?:phải không|đúng không|hay không|là gì|ở đâu)\s*[.!]?$", re.IGNORECASE)
_NOISE = re.compile(
    r"\b(?:chỉ là|nói đùa|câu đùa|giả sử|ví dụ như|đi họp|công tác)\b",
    re.IGNORECASE,
)
_JOKE_QUALIFIER = re.compile(
    r"\b(?:chỉ là câu đùa|nói đùa thôi|đùa thôi)\b", re.IGNORECASE
)


def extract_profile_updates(message: str) -> dict[str, str]:
    """Return the latest explicit assertion for each supported profile field."""
    updates: dict[str, str] = {}
    for sentence in split_sentences(message):
        if sentence.endswith("?") or _QUESTION.search(sentence):
            continue
        if sentence.casefold().startswith(("nếu ", "giả sử ", "ví dụ ")):
            continue
        for field, pattern in _FACT_PATTERNS.items():
            for match in pattern.finditer(sentence):
                candidate = sentence[match.end():]
                if _JOKE_QUALIFIER.search(candidate):
                    continue
                value = _VALUE_END.split(candidate, maxsplit=1)[0]
                if field not in ("response_style", "interests"):
                    value = re.split(r"[,;]", value, maxsplit=1)[0]
                if field == "profession":
                    value = re.split(r"\s+(?:cho|tại|ở)\s+", value, maxsplit=1, flags=re.IGNORECASE)[0]
                    if re.match(
                        r"(?:việc|bài tập|bài lab|dự án|sống|sinh sống|định cư|ở|thế nào|gì)\b",
                        value, re.IGNORECASE,
                    ):
                        continue
                if field == "location":
                    value = re.split(
                        r"\s+(?:trong|từ tuần|vài|mỗi ngày|hôm nay)\b",
                        value, maxsplit=1, flags=re.IGNORECASE,
                    )[0]
                value = value.strip(" \t.,;:!?")
                if value and len(value) <= 160 and not _NOISE.search(value):
                    updates[field] = value
    return updates


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Keep current profile facts and a bounded set of short conversation excerpts."""
    if max_items <= 0:
        return ""

    facts: dict[str, str] = {}
    excerpts: dict[str, None] = {}
    for message in messages:
        role = message["role"]
        content = message["content"]
        if role == "summary":
            for line in content.splitlines():
                key, _, value = line.partition(": ")
                if key in PROFILE_FIELDS:
                    facts[key] = value
                elif key == "context" and value:
                    excerpts[value] = None
            continue

        updates = extract_profile_updates(content) if role == "user" else {}
        if updates:
            for key, value in updates.items():
                facts.pop(key, None)
                facts[key] = value
        else:
            excerpt = " ".join(content.split())
            if excerpt:
                if len(excerpt) > 96:
                    excerpt = excerpt[:95].rstrip() + "…"
                excerpts.pop(excerpt, None)
                excerpts[excerpt] = None

    lines = [f"{key}: {value}" for key, value in list(facts.items())[-max_items:]]
    remaining = max_items - len(lines)
    if remaining:
        lines.extend(f"context: {excerpt}" for excerpt in list(excerpts)[-remaining:])
    return "\n".join(lines)


class _ThreadContext(TypedDict):
    messages: list[dict[str, str]]
    summary: str
    compactions: int


@dataclass
class CompactMemoryManager:
    """Compact older messages independently for each thread."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, _ThreadContext] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = thread["messages"]
        messages.append({"role": role, "content": content})
        older_count = len(messages) - max(0, self.keep_messages)
        if older_count <= 0:
            return
        context_tokens = estimate_tokens(thread["summary"])
        context_tokens += sum(estimate_tokens(message["content"]) for message in messages)
        if context_tokens <= self.threshold_tokens:
            return

        previous = {"role": "summary", "content": thread["summary"]}
        thread["summary"] = summarize_messages(
            [previous, *messages[:older_count]], max_items=len(PROFILE_FIELDS) + 2
        )
        del messages[:older_count]
        thread["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        thread = self.state.get(thread_id)
        if thread is None:
            return {"messages": [], "summary": "", "compactions": 0}
        return {
            "messages": [message.copy() for message in thread["messages"]],
            "summary": thread["summary"],
            "compactions": thread["compactions"],
        }

    def compaction_count(self, thread_id: str) -> int:
        thread = self.state.get(thread_id)
        return thread["compactions"] if thread is not None else 0
