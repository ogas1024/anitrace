"""Synthetic input for explicit demo initialization, never a live provider fallback."""
from dataclasses import dataclass

DEMO_WORK_ID = "11111111-1111-4111-8111-111111111111"


@dataclass(frozen=True)
class SubjectMetadata:
    subject_id: int
    name: str
    name_cn: str
    summary: str


def get_demo_subject() -> SubjectMetadata:
    return SubjectMetadata(
        subject_id=900000001,
        name="A Summer Beyond the Window (synthetic)",
        name_cn="窗外的夏天（合成示例）",
        summary="这是一个虚构的动画条目，用来试写当前资源的来源与备注。它不对应真实 Bangumi 收藏。",
    )
