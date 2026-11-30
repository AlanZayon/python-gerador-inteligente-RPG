# Blueprint Brief is the canonical GM play context

Play turns build LLM context through a single **Blueprint Brief** builder (deterministic, size-limited, scene/session-aware, with **GM Secret** only in private GM context). Opening hooks and former `opening_brief` fields are inputs or modes of that builder—not a parallel channel that sometimes appears on live turns and sometimes does not. We rejected dumping the full **Campaign Blueprint** into every prompt (cost, noise, secret leakage risk) and rejected keeping two brief pipelines (drift and untested gaps).
