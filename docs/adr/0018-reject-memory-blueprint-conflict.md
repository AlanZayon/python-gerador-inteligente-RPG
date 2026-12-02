# Reject Memory Entry writes that contradict Blueprint

`write_memory` must not persist a **Memory Entry** that grossly contradicts the **Campaign Blueprint** / **Entity Registry** (or hard **Campaign State** facts when checked) without an explicit retcon mechanism. Phase 4 rejects the write with an explicit error rather than storing silent falsehoods or inventing a full retcon-event system. A hypothesis **Memory Entry** may still be stored when it only negates a Blueprint attribute; observed and secret **Memory Entry** rows fail closed on that contradiction.
