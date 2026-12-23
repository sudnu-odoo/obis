"""Finding sessions by what they are called and by what was said in them."""

import json

from pydantic import BaseModel

from odoo_ai.core.workspace import SessionMeta, Workspace


class SearchHit(BaseModel):
    """A session that matches a search, with where the words were said."""

    project: str
    session: SessionMeta
    snippets: list[str]
    """Up to two passages of the conversation holding the words."""


BEFORE = 40
AFTER = 80
SNIPPETS = 2


def search(workspace: Workspace, query: str, limit: int) -> list[SearchHit]:
    """Sessions whose title or conversation holds every word of `query`: those named
    after it first, then the most recent. An empty query gives the recent sessions."""
    terms = [t.lower() for t in query.split()]
    hits: list[tuple[bool, SearchHit]] = []
    for project in workspace.list():
        for session in project.sessions:
            if not terms:
                hits.append((False, SearchHit(project=project.name, session=session, snippets=[])))
                continue
            found = _match(workspace, session, terms)
            if found is not None:
                in_title, snippets = found
                hit = SearchHit(project=project.name, session=session, snippets=snippets)
                hits.append((in_title, hit))
    hits.sort(key=lambda h: (h[0], h[1].session.updated_at), reverse=True)
    return [hit for _, hit in hits[:limit]]


def _match(
    workspace: Workspace, session: SessionMeta, terms: list[str]
) -> tuple[bool, list[str]] | None:
    """Whether every term is in the title, and the passages, when every term was said
    or is in the title."""
    title = session.title.lower()
    stored = _stored_text(workspace, session.id)
    if not _may_hold(f"{title}\n{stored.lower()}", terms):
        return None
    said = _said(stored)
    everything = f"{title}\n{chr(10).join(said).lower()}"
    if not all(t in everything for t in terms):
        return None
    snippets: list[str] = []
    for text in said:
        piece = snippet(text, terms)
        if piece is not None:
            snippets.append(piece)
            if len(snippets) == SNIPPETS:
                break
    return all(t in title for t in terms), snippets


def _stored_text(workspace: Workspace, id: str) -> str:
    try:
        return workspace.transcript_text(id)
    except (OSError, ValueError):
        return ""


def _may_hold(stored: str, terms: list[str]) -> bool:
    """A quick look at the stored JSON before parsing it. Words JSON escapes (with a
    quote, a backslash or a control character) are left to the full check."""
    return all(t in stored or not _stored_as_is(t) for t in terms)


def _stored_as_is(term: str) -> bool:
    return term.isascii() and '"' not in term and "\\" not in term and all(c >= " " for c in term)


def _said(stored: str) -> list[str]:
    """What the person and the assistant wrote, in order."""
    return [
        entry["text"]
        for entry in _entries(stored)
        if isinstance(entry, dict)
        and entry.get("role") in ("user", "assistant")
        and isinstance(entry.get("text"), str)
    ]


def _entries(stored: str) -> list[object]:
    """Every entry, read in one go; line by line, skipping unreadable ones, only when
    one of them is broken."""
    lines = [line for line in stored.splitlines() if line.strip()]
    try:
        return list(json.loads(f"[{','.join(lines)}]"))
    except ValueError:
        return [entry for line in lines if (entry := _parsed(line)) is not None]


def _parsed(line: str) -> object | None:
    try:
        return json.loads(line)
    except ValueError:
        return None


def snippet(text: str, terms: list[str]) -> str | None:
    """The text around the first word of the search found in `text`, on one line."""
    lower = text.lower()
    # Lowercasing can change the length of some letters: then match on the original.
    haystack = lower if len(lower) == len(text) else text
    at = next((i for t in terms if (i := haystack.find(t)) >= 0), None)
    if at is None:
        return None
    start = max(at - BEFORE, 0)
    end = min(at + AFTER, len(text))
    piece = " ".join(text[start:end].split())
    return f"{'…' if start > 0 else ''}{piece}{'…' if end < len(text) else ''}"
