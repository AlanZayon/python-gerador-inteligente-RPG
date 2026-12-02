"""Memory Brief selection: lexical relevance plus recency, not FIFO-of-window."""

from __future__ import annotations

from models.entities import Memory
from services.play.memory import select_memory_brief

# Previous prompt rule: keep the newest 50 scope matches, then the oldest 12.
_CHRONOLOGICAL_WINDOW = 50
_CHRONOLOGICAL_BRIEF = 12


def _entry(memory_id: str, content: str, created_at: str) -> dict:
    return {
        "id": memory_id,
        "campaign_id": "camp-1",
        "game_session_id": "sess-1",
        "scope": "campaign",
        "character_id": None,
        "content": content,
        "created_at": created_at,
    }


def test_older_relevant_memory_entry_outranks_recent_irrelevant():
    """Relevance beats recency: the chapel key is recalled over newer pier chatter."""
    old_relevant = _entry(
        "mem-chapel",
        "Captain Vesper hid the iron key in the chapel.",
        "2024-01-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-pier",
        "Gulls argued over fish scraps on the pier.",
        "2026-06-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I search the chapel for the iron key.",
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-chapel"]


def test_blueprint_brief_entity_recalls_older_memory_entry():
    """A Blueprint Brief entity name recalls an older Memory Entry the action does not name."""
    old_relevant = _entry(
        "mem-vesper",
        "Captain Vesper sealed the tide gate before dawn.",
        "2024-02-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-stew",
        "Someone complained that the stew was too salty.",
        "2026-03-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I look around the room.",
        blueprint_brief={
            "relevant_entities": {
                "npcs": [{"name": "Captain Vesper"}],
                "locations": [],
                "factions": [],
            }
        },
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-vesper"]


def test_active_quest_and_hard_state_recall_older_memory_entry():
    """Active quest ids and hard Campaign State names outrank newer unrelated chatter."""
    old_relevant = _entry(
        "mem-relic",
        "The choir hid the sunken relic under the nave.",
        "2023-05-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-figs",
        "The market sold dried figs until dusk.",
        "2026-05-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I wait.",
        campaign_state={
            "scene": "Quiet Watch",
            "location": "Outer Wall",
            "quests": {
                "sunken-relic": {
                    "status": "active",
                    "notes": "The market sold dried figs until dusk.",
                }
            },
        },
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-relic"]


def test_active_quest_title_recalls_older_memory_entry():
    """An active quest title recalls an older Memory Entry the quest id does not name."""
    old_relevant = _entry(
        "mem-rite",
        "The choir hid the lantern rite under the nave.",
        "2023-05-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-figs",
        "The market sold dried figs until dusk.",
        "2026-05-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I wait.",
        campaign_state={
            "quests": {
                "q-9": {
                    "title": "Lantern Rite",
                    "status": "active",
                    "notes": "The market sold dried figs until dusk.",
                }
            }
        },
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-rite"]


def test_finished_quest_does_not_outrank_newer_unrelated_memory():
    """A completed quest title and id do not rank like an active quest."""
    old_quest = _entry(
        "mem-rite",
        "The choir hid the lantern rite under the nave.",
        "2023-05-01T00:00:00",
    )
    recent_unrelated = _entry(
        "mem-figs",
        "The market sold dried figs until dusk.",
        "2026-05-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_unrelated, old_quest],
        player_action="I wait.",
        campaign_state={
            "quests": {
                "lantern-rite": {
                    "title": "Lantern Rite",
                    "status": "completed",
                }
            }
        },
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-figs"]


def test_blueprint_scene_name_recalls_older_memory_entry():
    """The Blueprint Brief scene name is a ranking signal, not only entity cards."""
    old_relevant = _entry(
        "mem-gate",
        "The tide gate sticks when the moon is high.",
        "2022-01-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-bread",
        "The baker burned the morning loaves.",
        "2026-01-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I wait.",
        blueprint_brief={
            "current_scene": {"name": "Tide Gate", "location": "Moon Causeway"},
            "relevant_entities": {"npcs": [], "locations": [], "factions": []},
        },
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-gate"]


def test_equal_relevance_prefers_the_more_recent_memory_entry():
    """Recency breaks ties. It does not outrank a stronger lexical hit."""
    older = _entry(
        "mem-old-key",
        "The iron key was moved to the chapel.",
        "2024-01-01T00:00:00",
    )
    newer = _entry(
        "mem-new-key",
        "The iron key was seen in the chapel again.",
        "2026-01-01T00:00:00",
    )

    brief = select_memory_brief(
        [older, newer],
        player_action="Where is the iron key in the chapel?",
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-new-key"]


def test_equal_relevance_and_recency_orders_by_memory_id():
    """Ties do not follow candidate input order."""
    first = _entry("mem-b", "The iron key is in the chapel.", "2024-01-01T00:00:00")
    second = _entry("mem-a", "The iron key is in the chapel.", "2024-01-01T00:00:00")
    action = "Where is the iron key in the chapel?"

    forward = select_memory_brief([first, second], player_action=action, limit=2)
    backward = select_memory_brief([second, first], player_action=action, limit=2)

    assert [item["id"] for item in forward] == ["mem-a", "mem-b"]
    assert [item["id"] for item in backward] == ["mem-a", "mem-b"]


def test_campaign_state_npc_name_recalls_older_memory_entry():
    old_relevant = _entry(
        "mem-voss",
        "Harbormaster Voss keeps a second ledger.",
        "2021-04-01T00:00:00",
    )
    recent_irrelevant = _entry(
        "mem-figs",
        "The market sold dried figs until dusk.",
        "2026-04-01T00:00:00",
    )

    brief = select_memory_brief(
        [recent_irrelevant, old_relevant],
        player_action="I wait.",
        campaign_state={"npc_flags": {"Harbormaster Voss": "wary"}},
        limit=1,
    )

    assert [item["id"] for item in brief] == ["mem-voss"]


def _chronological_baseline(memories: list[dict]) -> list[str]:
    """Oldest brief rows inside the old newest-window. Independent of the ranker."""
    newest = sorted(memories, key=lambda item: item["created_at"], reverse=True)
    window = newest[:_CHRONOLOGICAL_WINDOW]
    oldest_of_window = list(reversed(window))
    return [item["id"] for item in oldest_of_window[:_CHRONOLOGICAL_BRIEF]]


def test_ranked_brief_includes_relevant_memory_the_chronological_window_drops():
    """Same entries: FIFO-of-window misses Saltwharf; relevance ranking recalls it."""
    old_relevant = _entry(
        "mem-saltwharf",
        "The dock guild sealed the vault at Saltwharf.",
        "2020-01-01T00:00:00",
    )
    noise = [
        _entry(
            f"noise-{index:02d}",
            f"The kettle whistled in the empty galley ({index}).",
            f"2024-06-01T00:{index:02d}:00",
        )
        for index in range(_CHRONOLOGICAL_WINDOW)
    ]
    entries = [old_relevant, *noise]
    baseline_ids = _chronological_baseline(entries)

    assert baseline_ids == [f"noise-{index:02d}" for index in range(_CHRONOLOGICAL_BRIEF)]
    assert "mem-saltwharf" not in baseline_ids

    brief = select_memory_brief(
        entries,
        player_action="I ask the dock guild about the Saltwharf vault.",
        limit=_CHRONOLOGICAL_BRIEF,
    )

    assert brief[0]["id"] == "mem-saltwharf"
    assert [item["id"] for item in brief] != baseline_ids


def test_memory_entry_has_no_embedding_column():
    column_names = {column.name for column in Memory.__table__.columns}
    assert "embedding" not in column_names
    assert not any("vector" in name for name in column_names)
