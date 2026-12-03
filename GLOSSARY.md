# Arcane Forge — AI Game Master

Personal / portfolio platform: upload a rulebook and character sheets, generate a campaign, then play it online with friends via Clerk, WebSocket, and voice. Not a commercial product — billing, credits, plans, and Stripe are out of scope and to be removed.

## Language

### Generation (onboarding pipeline)

**Job**:
One async generation unit: rulebook PDF + params (+ optional sheets) → Markdown manuscript and structured plan data. A Job is not playable until the host explicitly creates a Campaign from it.
_Avoid_: Campaign (for the generation artifact alone)

**Campaign Blueprint**:
The durable structured design of a campaign (formerly “Campaign State” / plan JSON): factions, NPCs, locations, fronts, mysteries, manuscript sessions, secrets, endings. Copied onto the Campaign when the host chooses to play.
_Avoid_: Campaign State (for the plan), plan (as the product name)

**Blueprint Brief**:
Deterministic, size-limited slice of the **Campaign Blueprint** built for one GM turn (current manuscript session/scene, relevant **Planned Entity** entries, active story elements, constraints). Canonical play context builder: opening/hook material is an input or mode of this brief, not a separate parallel channel. **GM Secret** stays in private GM context, never in player payloads, public events, or TTS. If scene linkage is weak, the brief stays honestly thin—no fabricated relationships.
_Avoid_: Blueprint Slice (as product name), dumping the full Blueprint into the prompt, dual opening_brief pipelines

**Planned Entity**:
An NPC, location, faction, front, mystery, or similar narrative entity that belongs to the **Campaign Blueprint**, identified in Phase 1 by normalized name.
_Avoid_: treating any LLM-mentioned name as planned

**Entity Registry**:
Deterministic set of **Planned Entity** identities derived from the **Campaign Blueprint** (Phase 1: normalized names). The backend uses it to accept or reject play mutations; the LLM cannot enlarge it by mentioning a new name.
_Avoid_: name_registry as a play authority without wiring, fuzzy membership

**Dynamic Entity**:
A narrative entity created during play by an explicit authorized domain operation—not present in the original **Campaign Blueprint**. It may enter **Campaign State** only when so marked; narration alone does not make it canonical. Phase 1 does not ship create flows (reject-only).
_Avoid_: silently promoting improvisation into Blueprint facts

**Manuscript Session**:
A planned chapter in the Blueprint / Markdown (`Session N`). Not a live multiplayer room.
_Avoid_: Session (unqualified), GameSession

**BookIndex**:
Indexed rulebook identity used by RAG (`book_id`, fingerprint, embeddings).
_Avoid_: Rulebook (as a DB table name unless introduced later)

**Book Fact**:
A rule, setting detail, term, entity, or procedure supported by recovered **BookIndex** excerpts (or other attested book evidence). May be presented as official book content.
_Avoid_: treating campaign invention as Book Fact

**Derived Element**:
A creative inference compatible with **Book Fact**s but not itself attested as official book text. Must remain recognizable as creation, not lore-of-record from the PDF.
_Avoid_: labeling derivatives as Book Fact

**Campaign Original**:
Story material created for this **Campaign** / **Campaign Blueprint** (characters, conflicts, scenes) that fits the premises without claiming to be from the PDF.
_Avoid_: presenting originals as official book lore or rules

**Unknown Information**:
Content not supported by book evidence, Blueprint, **Campaign State**, or recovered memory. Must not be asserted as Book Fact or official lore.
_Avoid_: filling gaps by inventing “official” rules or setting

**Chunk Provenance**:
Association of an indexed text chunk with the source page range it came from (`page_start` / `page_end` when known). Unknown for legacy indexes until explicit reindex; never invented without evidence.
_Avoid_: guessing page numbers after markers were stripped

**Retrieval Weak**:
Backend signal that recovered **BookIndex** evidence is insufficient to treat rules or book facts as confirmed. The GM must not assert specific book rules as fact; may retry lookup within existing tool-round limits, admit insufficiency, or use an explicitly labeled preset fallback—not silent invention. Phase 2 ships the signal and conservative behavior before any calibrated numeric floor is treated as gospel (ADR 0012).
_Avoid_: treating top-k alone as proof of relevance, inventing rules when evidence is thin, hard-coded similarity cutoffs without measurement

### Play (runtime)

**Campaign**:
A playable world instance seeded from a completed Job (Blueprint + knowledge handles + membership). The thing players join.
_Avoid_: Job (once play has started)

**Campaign State**:
Mutable runtime truth of what has happened in play (NPC status, quest progress, relationships, inventory/HP if tracked, current scene, pending Roll Call, active Combat Encounter). Distinct from the Blueprint.
_Avoid_: Blueprint, World State (prefer this term unless a narrower synonym is needed)

**Combat Encounter**:
An active fight tracked in Campaign State: combatants, initiative order, turn pointer, and optional resources (HP, status tags). Procedures (how to roll initiative, attack, damage) come from the uploaded BookIndex via `lookup_rules` — not from a compiled rules engine. Distinct from Blueprint manuscript “Combat:” sections.
_Avoid_: combat engine, VTT encounter, treating narration alone as HP authority

**Combatant**:
A PC or NPC row inside a Combat Encounter (name, side, initiative, optional hp/max_hp, resources, status). PCs link to a claimed Character; NPCs live only in the encounter.
_Avoid_: Character (for NPCs), Player

**Roll Call**:
A GM-issued request that a specific Character confirm a check. It lives in Campaign State until resolved. The server owns the RNG; the Player only authorizes the roll. A Roll Call may offer alternative checks; the Player chooses one, then the server resolves. Used for PC combat rolls as well as exploration checks.
_Avoid_: player dice, client RNG, treating confirmation as the result

**GameSession**:
A live multiplayer room for a Campaign (lobby → active → ended), with invite and presence.
_Avoid_: Session (unqualified), Stripe session, browser session

**Player**:
A seat in a Campaign / GameSession: a User participating at the table, optionally bound to a Character.
_Avoid_: User (when meaning the seat), Character

**Character**:
A player character on the Campaign roster (from sheets uploaded at generation). A Player **claims** one Character in the lobby. Not an NPC.
_Avoid_: Player, NPC

**User**:
A Clerk-authenticated account. May hold many Player seats across Campaigns.
_Avoid_: Player

**NPC**:
A non-player character that is a **Planned Entity** and/or a **Dynamic Entity**, with runtime status living in **Campaign State**.
_Avoid_: Character, Player

**GM Secret**:
Blueprint-only knowledge for the Game Master (`secrets_gm` and equivalent private brief fields). Never shown to players, public events, or voice narration.
_Avoid_: putting secrets in shared memories or player-facing prompts

**Character-private knowledge**:
Campaign memory that is true in the world but only known to a specific Character or subset of Characters. The GM may know it; players only receive what their Character is allowed to know.
_Avoid_: public memory, shared memory

**Memory Entry**:
One persisted play recollection for a **Campaign**, with a scope (`session`, `campaign`, or `character_private`) and optional **Memory Kind**. Distinct from **BookIndex** chunks and from **Campaign State**.
_Avoid_: embedding row, RAG chunk, treating every GM sentence as a Memory Entry

**Memory Kind**:
Classification of a **Memory Entry**: `observed` (default), `hypothesis`, or `secret`. Guides trust and conflict handling; does not by itself grant player visibility.
_Avoid_: importance score as a substitute for kind, unlabeled invention as observed fact

**Memory Brief**:
Deterministic, size-limited set of **Memory Entry** rows selected for one GM turn (or session opening) by relevance and recency under the caller's scopes—not merely the oldest rows in a recent chronological window.
_Avoid_: dumping the full memory table, FIFO-only prompt packing, calling the Brief itself "Semantic Memory"

**Memory Brief Gold Set**:
Versioned fixtures and paraphrase/relevance probes that score **Memory Brief** selection (Precision@k / recall of expected **Memory Entry** ids, plus privacy non-leakage)—distinct from the **Retrieval Gold Set** for **BookIndex** chunks.
_Avoid_: treating book retrieval metrics as memory metrics, requiring live campaign transcripts for CI

### AI / authority

**Game Master Runtime**:
The application loop that turns player intent + Blueprint + Campaign State + memory + rules retrieval into GM decisions, tool calls, narration, and state updates.
_Avoid_: chatbot, LLM alone as source of truth

**GM Tool**:
A server-side capability the GM agent may invoke (rules lookup, Roll Call, dice, state updates). Results are authoritative; the model does not invent dice/HP outcomes when a tool exists.

**Turn Trace**:
Safe metadata for one GM turn or opening (and analogous **Job** generation steps): correlation ids, **Prompt Version** / context-builder version, retrieved chunk ids with scores and **Chunk Provenance** when known, **Retrieval Weak**, tools, latencies, and token counts when available—never full prompts, sheets, **GM Secret**, or **Character-private knowledge** text.
_Avoid_: dumping prompt bodies into logs, treating Sentry alone as a Turn Trace

**Prompt Version**:
Stable identifier (version and/or content hash) for a prompt template or context builder so a **Turn Trace** can correlate outcomes with the text that was used.
_Avoid_: unnamed prompt drift, requiring an external prompt registry to start

**Retrieval Gold Set**:
Labeled queries against a reference **BookIndex** (mechanics, lore, entities, missing-answer cases) used to measure retrieval quality (e.g. Precision@k, empty/false-positive rates) in CI with fixtures.
_Avoid_: treating live production traffic as the only gold labels, LLM-as-judge as a substitute for labeled neighbors

### Voice

**Narration**:
Voice-layer object (speaker, table text, optional Voice Direction) sent to the Voice Director after Campaign State is already saved. Distinct from the GM's public table-narration string.
_Avoid_: treating TTS audio as game authority

**Voice Direction**:
Audiovisual delivery hints (Audio Tags such as `[whispers]`). Never changes rules, Campaign State, inventory, combat, or quests.
_Avoid_: mapping tags to game logic

**Voice Profile**:
Configured mapping from speaker name (`gm`, `villain`, …) to an ElevenLabs `voice_id`. Unknown speakers fall back to the GM profile.
_Avoid_: scattering raw voice IDs through Game Master code

**Voice Director**:
Turns Narration into provider input (resolve speaker, apply Audio Tags, call TTS). Does not know RPG rules.
