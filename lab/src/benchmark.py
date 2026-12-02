from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    """Read a suite in the order provided by its JSON dataset."""
    return json.loads(path.read_text(encoding="utf-8"))


def _matched_fact_count(answer: str, expected: list[str]) -> int:
    normalized_answer = unicodedata.normalize("NFC", answer).casefold()
    normalized_facts = [unicodedata.normalize("NFC", fact).casefold() for fact in expected]
    return sum(1 for fact in normalized_facts if fact and fact in normalized_answer)


def recall_points(answer: str, expected: list[str]) -> float:
    """Award full, partial, or zero credit for the expected facts."""
    matches = _matched_fact_count(answer, expected)
    if matches == 0:
        return 0.0
    return 1.0 if matches == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Score substring coverage on a 0–5 scale without judging semantics."""
    return 5.0 * _matched_fact_count(answer, expected) / len(expected) if expected else 0.0


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    """Train and immediately recall each conversation on separate threads."""
    users = dict.fromkeys(conversation["user_id"] for conversation in conversations)
    initial_bytes = sum(agent.memory_file_size(user_id) for user_id in users)
    threads: list[str] = []
    recall_scores: list[float] = []
    quality_scores: list[float] = []

    for index, conversation in enumerate(conversations):
        user_id = conversation["user_id"]
        training_thread = f"{index}:training"
        threads.append(training_thread)
        for turn in conversation["turns"]:
            agent.reply(user_id, training_thread, turn)

        for question_index, item in enumerate(conversation["recall_questions"]):
            recall_thread = f"{index}:recall:{question_index}"
            threads.append(recall_thread)
            answer = agent.reply(user_id, recall_thread, item["question"])["response"]
            expected = item["expected_contains"]
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))

    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=mean(recall_scores) if recall_scores else 0.0,
        response_quality=mean(quality_scores) if quality_scores else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user_id) for user_id in users) - initial_bytes,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    """Format the six benchmark metrics as a Markdown table."""
    headers = (
        "Agent",
        "Agent tokens only",
        "Prompt tokens processed",
        "Cross-session recall",
        "Response quality",
        "Memory growth (bytes)",
        "Compactions",
    )
    table = [
        "| " + " | ".join(headers) + " |",
        "| --- |" + " ---: |" * (len(headers) - 1),
    ]
    for row in rows:
        values = (
            row.agent_name,
            str(row.agent_tokens_only),
            str(row.prompt_tokens_processed),
            f"{row.recall_score:.3f}",
            f"{row.response_quality:.3f}",
            str(row.memory_growth_bytes),
            str(row.compactions),
        )
        table.append("| " + " | ".join(values) + " |")
    return "\n".join(table)


def main() -> None:
    """Compare both agents with separate temporary state for each suite."""
    config = load_config(Path(__file__).resolve().parents[2])
    suites = (
        ("Standard benchmark", "conversations.json"),
        ("Long-context stress benchmark", "advanced_long_context.json"),
    )

    for index, (title, filename) in enumerate(suites):
        conversations = load_conversations(config.data_dir / filename)
        with TemporaryDirectory(prefix="memory-benchmark-") as directory:
            rows = []
            for agent_name, agent_class in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
                suite_config = replace(config, state_dir=Path(directory) / agent_name, live_mode=False)
                agent = agent_class(suite_config, force_offline=True)
                rows.append(run_agent_benchmark(agent_name, agent, conversations, suite_config))
        if index:
            print()
        print(f"## {title}\n")
        print(format_rows(rows))


if __name__ == "__main__":
    main()
