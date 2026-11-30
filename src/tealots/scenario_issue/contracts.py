from dataclasses import dataclass
from datetime import datetime
from typing import Any


class ScenarioIssueError(ValueError):
    """申请单或答复无法继续签发时抛出，带稳定的错误码与字段说明。"""

    def __init__(self, code: str, fields: dict[str, str]):
        super().__init__(code)
        self.code = code
        self.fields = fields


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    """一套原样的申请条件；`criteria` 为 None 或 `reasons` 非空表示该套说不通。"""

    scenario_id: str
    criteria: dict[str, Any]
    reasons: tuple[str, ...]
    occurrences: int

    @property
    def tenable(self):
        return not self.reasons


@dataclass(frozen=True, slots=True)
class ScenarioApplication:
    text: str
    as_of: datetime
    top_k: int
    criteria: dict[str, Any]
    specs: tuple[ScenarioSpec, ...]


@dataclass(frozen=True, slots=True)
class ScenarioExecution:
    """单套条件独立检索、独立准入、独立截位后的结果。"""

    spec: ScenarioSpec
    status: str
    signed: tuple[str, ...] = ()
    ranks: dict[str, int] | None = None
    counts: dict[str, int] | None = None

    @property
    def tenable(self):
        return self.spec.tenable

    def as_receipt(self):
        return {'scenario_id': self.spec.scenario_id, 'criteria': self.spec.criteria,
                'occurrences': self.spec.occurrences, 'tenable': self.tenable,
                'reasons': list(self.spec.reasons), 'status': self.status,
                'counts': self.counts, 'signed': list(self.signed)}
