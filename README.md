# DHONI: Local-Only Zero-Cost Personal Assistant

DHONI is a private, local-only AI personal assistant running on **EMPEROR-79** (Intel i5-8365U, 8GB RAM, Windows 11 Pro). It operates with **zero cloud dependencies** and **zero cost**, powered by local LLMs via Ollama (`qwen2.5:1.5b`), a local SQLite memory store, an Obsidian-compatible markdown vault, and a FastAPI web dashboard.

---

## Architecture & Features

- **Brain & RAG Engine**: Local LLM execution via Ollama + FTS5 full-text search over local markdown vault notes (`D:\dhoni-data\vault`).
- **Memory Store**: Encrypted credentials vault (`vault_manager.py`) + structured fact memory (`memory.db`).
- **Tools & MCP**: Sandzoned local tool executor (`tool_executor.py`) and local MCP server (`mcp_server.py`).
- **Background Scheduler**: Autonomous task queue and background watchdog service.
- **FastAPI Gateway & Web Dashboard**: REST API endpoints and web UI dashboard (`http://localhost:8000/dashboard`).
- **Security Guard**: Strict local network isolation (`sandbox_guard.py`).

---

## Quick Start Guide

1. **Start Ollama Service**:
   Ensure Ollama is running in the background (`ollama serve`).

2. **Start DHONI Services (Startup Registration)**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 install
   powershell -ExecutionPolicy Bypass -File D:\DHONI\setup.ps1 start
   ```

3. **Access Local Dashboard & Chat**:
   Open your browser and navigate to:
   `http://localhost:8000/dashboard`

4. **Run CLI Chat**:
   ```powershell
   python D:\DHONI\brain\cli.py
   ```

5. **Run Unit Tests**:
   ```powershell
   python -m unittest discover -s D:\DHONI\tests -p "test_*.py"
   ```
