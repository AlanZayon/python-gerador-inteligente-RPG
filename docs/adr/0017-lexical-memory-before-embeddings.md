# Lexical Memory Brief before embeddings

Phase 4 ranks **Memory Entry** rows for the **Memory Brief** with deterministic lexical relevance plus recency (scene/Blueprint Brief entities, player action, active quests/state names, scopes). No memory vector store or embedding column ships until a measured recall gain beats this lexical baseline (roadmap §11.5). ADR 0021 records that measurement. This lexical baseline stays the production **Memory Brief** until a human accepts 0021.
