"""Play query intent: deterministic templates observable on retrieve_typed."""

import logging
from unittest.mock import patch

import numpy as np

from services.rag.faiss_store import save_index
from services.play.gm.rag_context import lookup_rule_excerpts, retrieve_gm_rules


def _index(tmp_path, monkeypatch, book_id="rules"):
    monkeypatch.setattr("services.rag.faiss_store.RAG_INDEX_DIR", tmp_path)
    monkeypatch.delenv("RAG_SCORE_FLOOR", raising=False)
    save_index(
        book_id,
        [
            {
                "id": 0,
                "text": "The sunken city was built by the tide priests.",
                "token_count": 9,
                "page_start": 20,
                "page_end": 21,
            }
        ],
        np.array([[0.0, 1.0]], dtype=np.float32),
        meta={"source_pdf": "test.pdf"},
    )


@patch("services.rag.typed_retrieval.embed_texts")
def test_lore_ask_retrieves_lore_query_not_mechanics_template(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieved = retrieve_gm_rules(
            book_id="rules",
            player_action="What is the history of the sunken city?",
            system_preset="dnd5e",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "Setting and lore: named locations, factions, creatures, history, culture, "
        "and landmarks. Player action: What is the history of the sunken city?"
    )
    assert "category=lore" in caplog.text
    assert "ability checks" not in embedded.lower()
    assert "when to call for a roll" not in embedded.lower()
    excerpts = retrieved["excerpts"]
    assert excerpts[0]["text"] == "The sunken city was built by the tide priests."


@patch("services.rag.typed_retrieval.embed_texts")
def test_entity_ask_retrieves_entity_query_not_mechanics_or_lore(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="Who is the daimyo of the northern clan?",
            system_preset="dnd5e",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "Named entity: NPC, faction, creature, location, or organization identity "
        "and relationships. Player action: Who is the daimyo of the northern clan?"
    )
    assert "category=entity" in caplog.text
    assert "ability checks" not in embedded.lower()
    assert embedded.startswith("Named entity:")


@patch("services.rag.typed_retrieval.embed_texts")
def test_procedure_ask_retrieves_procedure_query_not_mechanics_dump(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="How do I roll initiative?",
            system_preset="dnd5e",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "Procedure: ordered steps to resolve the action, including checks, "
        "initiative, attack, and damage when relevant. "
        "Player action: How do I roll initiative?"
    )
    assert "category=procedure" in caplog.text
    assert "ability checks" not in embedded.lower()
    assert "when to call for a roll" not in embedded.lower()


@patch("services.rag.typed_retrieval.embed_texts")
def test_attack_action_stays_on_the_mechanics_query(mock_embed, tmp_path, monkeypatch, caplog):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="I attack the bandit",
            system_preset="generic",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "RPG game mechanics combat skills magic rules checks difficulty "
        "initiative attack damage defense hit points conditions turn order "
        "RPG rules, checks, difficulty, and when to call for a roll. "
        "combat initiative attack damage defense armor hit points "
        "conditions wounds turn order "
        "Player action: I attack the bandit"
    )
    assert "category=mechanics" in caplog.text
    assert "Setting and lore:" not in embedded
    assert not embedded.startswith("Procedure:")
    assert not embedded.startswith("Named entity:")


@patch("services.rag.typed_retrieval.embed_texts")
def test_lookup_rules_lore_query_uses_lore_template_not_raw_text(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        lookup_rule_excerpts(
            book_id="rules",
            query="What is the history of the sunken city?",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "Setting and lore: named locations, factions, creatures, history, culture, "
        "and landmarks. Player action: What is the history of the sunken city?"
    )
    assert "category=lore" in caplog.text
    assert embedded != "What is the history of the sunken city?"


@patch("services.rag.typed_retrieval.embed_texts")
def test_setting_ask_uses_lore_template_not_mechanics(mock_embed, tmp_path, monkeypatch, caplog):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="What is the setting of the northern wastes?",
            scene="Harbor",
            location="Docks",
            character_name="Mira",
            system_preset="dnd5e",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded == (
        "Setting and lore: named locations, factions, creatures, history, culture, "
        "and landmarks. Player action: What is the setting of the northern wastes? "
        "Current scene: Harbor Location: Docks Acting character: Mira"
    )
    assert "category=lore" in caplog.text
    assert "ability checks" not in embedded.lower()


@patch("services.rag.typed_retrieval.embed_texts")
def test_lookup_rules_mechanics_query_keeps_the_system_preset(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        lookup_rule_excerpts(
            book_id="rules",
            query="climbing checks",
            system_preset="dnd5e",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert embedded.startswith(
        "Dungeons and Dragons 5e combat spells ability checks rest hit points "
        "armor class saving throws conditions "
    )
    assert "Player action: climbing checks" in embedded
    assert "category=mechanics" in caplog.text
    assert "Setting and lore:" not in embedded


@patch("services.llm_client.chat_completion")
@patch("services.rag.typed_retrieval.embed_texts")
def test_lore_query_is_deterministic_and_does_not_call_an_llm(
    mock_embed, mock_chat, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)
    ask = "Qual é a história da cidade submersa?"

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(book_id="rules", player_action=ask, system_preset="dnd5e", top_k=1)
        retrieve_gm_rules(book_id="rules", player_action=ask, system_preset="dnd5e", top_k=1)

    first, second = (call.args[0][0] for call in mock_embed.call_args_list)
    assert first == second
    assert first == (
        "Setting and lore: named locations, factions, creatures, history, culture, "
        "and landmarks. Player action: Qual é a história da cidade submersa?"
    )
    assert caplog.text.count("category=lore") == 2
    assert "ability checks" not in first.lower()
    mock_chat.assert_not_called()


@patch("services.rag.typed_retrieval.embed_texts")
def test_portuguese_entity_and_procedure_asks_keep_their_templates(
    mock_embed, tmp_path, monkeypatch, caplog
):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="Quem é o daimyo do clã do norte?",
            system_preset="dnd5e",
            top_k=1,
        )
    entity_query = mock_embed.call_args.args[0][0]
    assert entity_query.startswith("Named entity:")
    assert "Player action: Quem é o daimyo do clã do norte?" in entity_query
    assert "category=entity" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="Como faço para rolar iniciativa?",
            system_preset="dnd5e",
            top_k=1,
        )
    procedure_query = mock_embed.call_args.args[0][0]
    assert procedure_query.startswith("Procedure:")
    assert "Player action: Como faço para rolar iniciativa?" in procedure_query
    assert "category=procedure" in caplog.text
    assert "ability checks" not in procedure_query.lower()


@patch("services.rag.typed_retrieval.embed_texts")
def test_setting_a_trap_stays_a_mechanics_query(mock_embed, tmp_path, monkeypatch, caplog):
    _index(tmp_path, monkeypatch)
    mock_embed.return_value = np.array([[0.0, 1.0]], dtype=np.float32)

    with caplog.at_level(logging.INFO):
        retrieve_gm_rules(
            book_id="rules",
            player_action="I am setting the trap",
            system_preset="generic",
            top_k=1,
        )

    embedded = mock_embed.call_args.args[0][0]
    assert "category=mechanics" in caplog.text
    assert "when to call for a roll" in embedded
    assert "Setting and lore:" not in embedded
    assert "Player action: I am setting the trap" in embedded
