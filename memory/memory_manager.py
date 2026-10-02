import os
import re
import sqlite3
from datetime import datetime

DB_PATH = r"D:\dhoni-data\memory.db"

# Words too common to search for in natural-language questions
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did", "do", "does",
    "for", "from", "had", "has", "have", "he", "her", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "just", "me", "my", "of", "on", "or", "our", "please", "say", "she",
    "should", "so", "than", "that", "the", "their", "them", "then", "there", "they", "this",
    "to", "too", "us", "was", "we", "were", "what", "when", "where", "which", "who", "why",
    "will", "with", "would", "you", "your", "about", "tell", "show", "find", "search",
}

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Structured memory table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT,
        key TEXT UNIQUE,
        value TEXT,
        updated_at TEXT
    )
    """)
    
    # FTS5 Full-Text Search table for documents and notes
    cursor.execute("""
    CREATE VIRTUAL TABLE IF NOT EXISTS vault_fts USING fts5(
        filename,
        content
    )
    """)
    
    conn.commit()
    conn.close()

def set_fact(category, key, value):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute("""
    INSERT INTO memory (category, key, value, updated_at)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(key) DO UPDATE SET
        category = excluded.category,
        value = excluded.value,
        updated_at = excluded.updated_at
    """, (category, key, value, now))
    conn.commit()
    conn.close()

def get_fact(key):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT category, value, updated_at FROM memory WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {"category": row[0], "value": row[1], "updated_at": row[2]}
    return None

def index_vault(vault_dir=r"D:\dhoni-data\vault"):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM vault_fts")
    
    if os.path.exists(vault_dir):
        for root, dirs, files in os.walk(vault_dir):
            for file in files:
                if file.endswith(".md"):
                    filepath = os.path.join(root, file)
                    relpath = os.path.relpath(filepath, vault_dir)
                    try:
                        with open(filepath, "r", encoding="utf-8") as f:
                            content = f.read()
                        cursor.execute("INSERT INTO vault_fts (filename, content) VALUES (?, ?)", (relpath, content))
                    except Exception as e:
                        print(f"Error reading {filepath}: {e}")
    conn.commit()
    conn.close()

def search_vault(query):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    # Natural-language queries: drop stopwords, OR the key terms (exact phrase match
    # on a full sentence would never hit). Terms are quoted for FTS5 safety.
    tokens = re.findall(r"[a-z0-9]+", (query or "").lower())
    terms = [t for t in tokens if t not in _STOPWORDS] or tokens
    terms = terms[:12]
    if not terms:
        conn.close()
        return []
    match = " OR ".join('"' + t + '"' for t in terms)
    try:
        cursor.execute(
            "SELECT filename, content FROM vault_fts WHERE vault_fts MATCH ? ORDER BY rank LIMIT 5",
            (match,),
        )
        results = [{"filename": row[0], "snippet": row[1][:200]} for row in cursor.fetchall()]
    except Exception:
        results = []
    conn.close()
    return results

if __name__ == "__main__":
    init_db()
    set_fact("system", "owner", "Dhruv")
    print("Database initialized and tested successfully.")
