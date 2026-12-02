from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore


def make_config(tmp_path: Path):
    """Use a separate offline state directory for each student test."""
    return replace(
        load_config(tmp_path),
        state_dir=tmp_path / "state",
        compact_threshold_tokens=80,
        compact_keep_messages=2,
        live_mode=False,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    original = "Sở thích: trà sen. Ghi chú: trà sen."
    updated = "Sở thích: trà gừng. Ghi chú: trà sen."

    assert store.read_text("mai") == ""
    assert store.file_size("mai") == 0
    path = store.write_text("mai", original)
    store.write_text("son", "Sở thích: nước cam.")

    assert path.name == "User.md"
    assert path.read_text(encoding="utf-8") == original
    assert store.edit_text("mai", "trà sen", "trà gừng") is True
    assert store.edit_text("mai", "trà chanh", "trà đào") is False
    assert UserProfileStore(store.root_dir).read_text("mai") == updated
    assert path.read_bytes() == updated.encode("utf-8")
    assert store.file_size("mai") == len(updated.encode("utf-8"))
    assert store.read_text("son") == "Sở thích: nước cam."


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    manager.append("study", "user", "Tôi tên là Bảo Trân.")
    manager.append("other", "user", "Một cuộc trò chuyện độc lập.")
    assert manager.compaction_count("study") == 0

    for index in range(8):
        manager.append("study", "user", ("Bối cảnh phân tích xu hướng sử dụng ứng dụng. " * 15) + str(index))

    recent = [
        {"role": "user", "content": "Ví dụ gần nhất có số liệu theo tuần."},
        {"role": "assistant", "content": "Mình đã ghi nhận ví dụ."},
    ]
    for message in recent:
        manager.append("study", message["role"], message["content"])

    context = manager.context("study")
    assert context["messages"] == recent
    assert "Bảo Trân" in context["summary"]
    assert context["compactions"] == manager.compaction_count("study") > 1
    assert manager.compaction_count("other") == 0
    assert manager.context("other")["messages"] == [
        {"role": "user", "content": "Một cuộc trò chuyện độc lập."}
    ]


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    question = "Tôi tên gì và hiện đang ở đâu?"

    for agent in (baseline, advanced):
        agent.reply("mai", "learn", "Tôi tên là Mai Chi. Tôi đang sống ở Leiden.")

    same_thread = baseline.reply("mai", "learn", question)["response"]
    assert "Mai Chi" in same_thread and "Leiden" in same_thread
    fresh_baseline = baseline.reply("mai", "fresh", question)["response"]
    assert "Mai Chi" not in fresh_baseline and "Leiden" not in fresh_baseline

    advanced.reply("mai", "update", "Giờ tôi sống ở Utrecht chứ không còn ở Leiden.")
    advanced.reply("mai", "update", "Tôi còn sống ở Leiden không?")
    advanced.reply("son", "learn", "Tôi tên là Đại Sơn. Tôi đang sống ở Quy Nhơn.")
    restarted = AdvancedAgent(config, force_offline=True)

    recalled = restarted.reply("mai", "fresh", question)["response"]
    assert "Mai Chi" in recalled and "Utrecht" in recalled
    assert all(old_value not in recalled for old_value in ("Leiden", "Đại Sơn", "Quy Nhơn"))
    assert restarted.memory_file_size("mai") > 0
    assert baseline.memory_file_size("mai") == 0


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    original = "Tôi tên là Hà Vy."
    turns = [original] + [
        ("Ghi chú về việc phân loại dữ liệu khảo sát và tổng hợp phản hồi. " * 12) + str(index)
        for index in range(20)
    ]
    for message in turns:
        baseline.reply("vy", "study", message)
        advanced.reply("vy", "study", message)

    assert advanced.token_usage("study") == baseline.token_usage("study") > 0
    assert advanced.compaction_count("study") > 1
    assert baseline.compaction_count("study") == 0
    assert 0 < advanced.prompt_token_usage("study") < baseline.prompt_token_usage("study")
    assert "Hà Vy" in advanced.reply("vy", "study", "Tôi tên gì?")["response"]
