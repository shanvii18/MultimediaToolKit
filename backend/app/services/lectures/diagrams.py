"""Diagrams: the model describes a small graph in JSON; we build the Mermaid text ourselves.

Building Mermaid on the server (our own node ids, labels quoted and stripped of special characters) means the
syntax cannot break. A graph that is not valid (unknown ids, too big, empty) gets one repair attempt; after
that it becomes a bulleted list, so a broken diagram is never shown.
"""

from __future__ import annotations

import re
from typing import Any

MAX_NODES = 12
# Inside a quoted Mermaid label only these can break or inject: quotes, backticks (markdown strings),
# "#" (entity codes), angle brackets (HTML), "|" (edge-label delimiter) and backslashes.
_BAD = re.compile(r'["`<>|#;\\]')


# Comparison signs carry meaning in a step ("item > A[mid]"), so they become look-alike symbols Mermaid
# can't read as markup instead of being stripped.
_SIGNS = [("<=", "≤"), (">=", "≥"), ("!=", "≠"), ("==", "="), ("<", "‹"), (">", "›")]


def _label(value: Any, limit: int = 60) -> str:
    text = value if isinstance(value, str) else ""
    for sign, symbol in _SIGNS:
        text = text.replace(sign, symbol)
    text = _BAD.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def problem(graph: Any) -> str | None:
    """Why ``graph`` can't be drawn, or None when it can."""
    if not isinstance(graph, dict):
        return "not an object"
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return "nodes and edges must be lists"
    if len(nodes) < 2 or len(nodes) > MAX_NODES:
        return f"needs 2 to {MAX_NODES} nodes, got {len(nodes) if isinstance(nodes, list) else 0}"
    ids = []
    for n in nodes:
        if not isinstance(n, dict) or not isinstance(n.get("id"), str) or not _label(n.get("label")):
            return "every node needs an id and a label"
        ids.append(n["id"])
    if len(set(ids)) != len(ids):
        return "node ids must be unique"
    if not edges:
        return "needs at least one edge"
    for e in edges:
        if not isinstance(e, dict) or e.get("from") not in ids or e.get("to") not in ids:
            return "every edge must connect two existing node ids"
    return None


# Soft pastel fills with a darker border of the same colour; text stays dark for print and contrast.
PALETTE = [
    ("#ffe4e6", "#e11d48"),  # rose
    ("#ffedd5", "#ea580c"),  # peach
    ("#fef9c3", "#ca8a04"),  # lemon
    ("#dcfce7", "#16a34a"),  # mint
    ("#ede9fe", "#7c3aed"),  # lavender
    ("#fce7f3", "#db2777"),  # pink
]


def to_mermaid(graph: dict[str, Any]) -> str:
    direction = "LR" if graph.get("direction") == "LR" else "TD"
    nodes = graph["nodes"]
    ids = {n["id"]: f"n{i + 1}" for i, n in enumerate(nodes)}
    targets = {e["to"] for e in graph["edges"]}
    sources = {e["from"] for e in graph["edges"]}
    lines = [f"flowchart {direction}"]
    for n in nodes:
        label = _label(n.get("label"))
        nid = ids[n["id"]]
        if label.endswith("?"):  # a decision
            lines.append(f'  {nid}{{"{label}"}}')
        elif n["id"] not in targets or n["id"] not in sources:  # start or end
            lines.append(f'  {nid}(["{label}"])')
        else:
            lines.append(f'  {nid}("{label}")')
    for e in graph["edges"][:30]:
        label = _label(e.get("label"), 40)
        arrow = f' -->|"{label}"| ' if label else " --> "
        lines.append(f"  {ids[e['from']]}{arrow}{ids[e['to']]}")
    for i, (fill, stroke) in enumerate(PALETTE):
        lines.append(f"  classDef c{i} fill:{fill},stroke:{stroke},stroke-width:2px,color:#1f2937")
    groups: dict[int, list[str]] = {}
    for i, n in enumerate(nodes):
        groups.setdefault(i % len(PALETTE), []).append(ids[n["id"]])
    for c, members in sorted(groups.items()):
        lines.append(f"  class {','.join(members)} c{c}")
    lines.append("  linkStyle default stroke:#9f1239,stroke-width:2px")
    return "\n".join(lines)


def to_points(graph: Any) -> list[str]:
    """Fallback when a diagram can't be drawn: the steps as a plain list."""
    if not isinstance(graph, dict):
        return []
    labels = {n.get("id"): _label(n.get("label")) for n in graph.get("nodes") or [] if isinstance(n, dict)}
    points = []
    for e in graph.get("edges") or []:
        if isinstance(e, dict) and labels.get(e.get("from")) and labels.get(e.get("to")):
            extra = f" ({_label(e.get('label'), 40)})" if _label(e.get("label"), 40) else ""
            points.append(f"{labels[e['from']]} → {labels[e['to']]}{extra}")
    if not points:
        points = [v for v in labels.values() if v]
    return points[:15]


def build(graph: Any, t: int | None) -> dict[str, Any]:
    """A ready-to-show diagram: Mermaid text when valid, otherwise a bulleted list."""
    title = _label((graph or {}).get("title") if isinstance(graph, dict) else "", 120) or "Diagram"
    if problem(graph) is None:
        assert isinstance(graph, dict)
        return {"title": title, "t": t, "mermaid": to_mermaid(graph), "points": to_points(graph)}
    return {"title": title, "t": t, "mermaid": None, "points": to_points(graph)}
