# Job completed requires a valid Campaign Blueprint

A generation **Job** may only reach `completed` when it has a valid, normalized **Campaign Blueprint**. Markdown-only success (including `fallback-full` without `blueprint_seed`) is rejected: the Job fails explicitly and cannot seed a **Campaign**. Partial manuscript may be retained for debugging. We rejected implicit “extract Blueprint from Markdown later” as a silent fallback; that path would need its own explicit, tested strategy if ever adopted.
