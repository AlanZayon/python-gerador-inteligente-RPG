# 04: Scopes, privacy, and leak tests

**Parent:** Phase 4 — Memory continuity and relevance-ranked Memory Brief (`.scratch/phase-4-memory-continuity/spec.md`)

**What to build:** Preserve `session` | `campaign` | `character_private`. GM may know private truths in internal context; other players must not receive others’ **Character-private knowledge**. **Memory Kind** remains orthogonal to scope. Substring scrub stays complementary, not the sole defense. Tests cover paraphrase and indirect leak attempts. Observability must not dump raw private memory text.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] character_private rows are not exposed on other characters’ filtered views
- [ ] GM internal context may still include private truths per existing GM rules
- [ ] Kind and scope stay orthogonal in tests
- [ ] Paraphrase / indirect leak attempts are covered; scrub is not the only asserted defense
- [ ] Observability paths under test omit raw private memory text
- [ ] Acceptance proven at the scopes/privacy seam
