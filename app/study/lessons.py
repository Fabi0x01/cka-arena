"""Pedagogical lesson dataclasses, 4-step SVG diagram models, and lookup across all 40 topics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class BuildingBlock:
    term: str
    role: str
    example: str


@dataclass(frozen=True)
class CodeAnnotation:
    line_hint: str
    explanation: str


@dataclass(frozen=True)
class WorkedSnippet:
    label: str
    code: str
    annotations: tuple[CodeAnnotation, ...]


@dataclass(frozen=True)
class WorkedExample:
    title: str
    scenario: str
    snippets: tuple[WorkedSnippet, ...]


@dataclass(frozen=True)
class DiagramNode:
    id: str
    label: str
    sublabel: str
    x: int
    y: int
    kind: str = "box"  # box | actor | store | gate | cluster


@dataclass(frozen=True)
class DiagramEdge:
    source: str
    target: str
    label: str = ""


@dataclass(frozen=True)
class DiagramStep:
    title: str
    caption: str
    active_nodes: tuple[str, ...]
    active_edges: tuple[tuple[str, str], ...]
    broken_nodes: tuple[str, ...] = ()
    badge: str = ""


@dataclass(frozen=True)
class VisualDiagram:
    title: str
    nodes: tuple[DiagramNode, ...]
    edges: tuple[DiagramEdge, ...]
    steps: tuple[DiagramStep, ...]


@dataclass(frozen=True)
class TopicLesson:
    topic_id: str
    why_it_exists: str
    mental_model: str
    building_blocks: tuple[BuildingBlock, ...]
    worked_example: WorkedExample
    diagram: VisualDiagram


def _load_all_lessons() -> dict[str, TopicLesson]:
    from app.study.lessons_arch import LESSONS_ARCH
    from app.study.lessons_network import LESSONS_NETWORK
    from app.study.lessons_storage_ts import LESSONS_STORAGE_TS
    from app.study.lessons_workloads import LESSONS_WORKLOADS

    merged: dict[str, TopicLesson] = {}
    for group in (LESSONS_ARCH, LESSONS_WORKLOADS, LESSONS_NETWORK, LESSONS_STORAGE_TS):
        for lesson in group:
            merged[lesson.topic_id] = lesson
    return merged


ALL_LESSONS: dict[str, TopicLesson] = _load_all_lessons()


def get_lesson(topic_id: str) -> dict[str, Any] | None:
    lesson = ALL_LESSONS.get(topic_id)
    if not lesson:
        return None
    data = asdict(lesson)
    # Convert tuple pairs in active_edges to JSON lists cleanly (already lists via asdict, normalize explicitly)
    for step in data["diagram"]["steps"]:
        step["active_edges"] = [[src, dst] for src, dst in step["active_edges"]]
    return data
