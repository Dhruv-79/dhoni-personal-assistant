import os
from memory.memory_manager import search_vault
from brain.rag_engine import query_llm

def summarize_vault_topic(query):
    snippets = search_vault(query)
    if not snippets:
        return f"No notes found in vault matching '{query}'."
    
    context = "\n\n".join([f"[{s['filename']}]: {s['snippet']}" for s in snippets])
    prompt = f"Summarize the following vault notes regarding '{query}':\n\n{context}\n\nSummary:"
    return query_llm(prompt)

if __name__ == "__main__":
    print("Skill loaded: summarize_vault_topic")
