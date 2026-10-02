"""Skill registry (Fix 2): declarative catalog of DHONI's abilities.

Fix 3's intent router matches user input against these triggers and dispatches
with 3-tier safety; until then /skills exposes the catalog and find_skills()
offers naive keyword matching.
"""

SKILLS = [
    {
        "id": "chat.qa",
        "name": "Chat & Q&A",
        "description": "Answer general questions grounded in vault context when relevant.",
        "triggers": ["what", "who", "how", "why", "explain", "tell me", "question"],
        "handler": "gateway.POST /chat",
        "safety": "silent",
    },
    {
        "id": "memory.remember",
        "name": "Remember a fact",
        "description": "Store a fact about Dhruv or the world into long-term memory.",
        "triggers": ["remember", "note that", "save that", "my name is", "don't forget"],
        "handler": "memory.memory_manager.set_fact",
        "safety": "notify",
    },
    {
        "id": "memory.recall",
        "name": "Recall a fact",
        "description": "Retrieve a previously remembered fact.",
        "triggers": ["what do you know about", "what is my", "recall", "do you remember"],
        "handler": "memory.memory_manager.get_fact",
        "safety": "silent",
    },
    {
        "id": "vault.search",
        "name": "Search my notes",
        "description": "Full-text search over the local vault (FTS5).",
        "triggers": ["search notes", "find in my notes", "my notes", "in the vault"],
        "handler": "memory.memory_manager.search_vault",
        "safety": "silent",
    },
    {
        "id": "vault.summarize",
        "name": "Summarize notes",
        "description": "Summarize vault notes on a topic.",
        "triggers": ["summarize", "summary of", "tldr"],
        "handler": "skills.summarizer.summarize_vault_topic",
        "safety": "silent",
    },
    {
        "id": "system.status",
        "name": "System status",
        "description": "Health of gateway, Ollama, vault, queue, watchdog heartbeat.",
        "triggers": ["status", "are you online", "system check", "health", "diagnostics"],
        "handler": "gateway.GET /status",
        "safety": "silent",
    },
    {
        "id": "time.date",
        "name": "Date & time",
        "description": "Real date/time from the live system clock (never from model memory).",
        "triggers": ["date", "what time", "what day", "today"],
        "handler": "brain.rag_engine.live_context",
        "safety": "silent",
    },
]


def find_skills(text, min_matches=1):
    """Naive keyword matcher - replaced by the intent router in Fix 3."""
    text = (text or "").lower()
    hits = []
    for s in SKILLS:
        score = sum(1 for t in s["triggers"] if t in text)
        if score >= min_matches:
            hits.append((score, s["id"], s["name"]))
    hits.sort(reverse=True)
    return [{"id": i, "name": n, "score": sc} for sc, i, n in hits]


def registry_payload():
    return {"count": len(SKILLS), "skills": SKILLS}


if __name__ == "__main__":
    import json
    print(json.dumps(registry_payload(), indent=2))
