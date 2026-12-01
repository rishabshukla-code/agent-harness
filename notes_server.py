import json
import os
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("notes")


DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes_db.json")


def load_notes():
    if not os.path.exists(DB_FILE):
        return []
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_notes(notes):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(notes, f, indent=2)


@mcp.tool()
def add_note(text: str) -> str:
    """Save a short note so it can be found later."""
    notes = load_notes()
    notes.append(text)
    save_notes(notes)
    return f"Saved note #{len(notes)}."


@mcp.tool()
def list_notes() -> str:
    """Return all saved notes, numbered from 1."""
    notes = load_notes()
    if not notes:
        return "There are no notes yet."
    return "\n".join(f"{i}. {n}" for i, n in enumerate(notes, start=1))


if __name__ == "__main__":
    mcp.run(transport="stdio")