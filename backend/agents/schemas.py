"""The JSON messages agents exchange."""
from dataclasses import asdict, dataclass, field


@dataclass
class Task:
    message: str
    kind: str = "all"                 # all | substation | feeder | dtc
    scope_id: int | None = None
    scope_name: str = "the whole network"
    pole_id: int | None = None        # asset id
    params: dict = field(default_factory=dict)


@dataclass
class Result:
    agent: str
    action: str
    status: str = "ok"                # ok | failed | skipped
    summary: str = ""
    facts: dict = field(default_factory=dict)        # numbers other agents may check
    tables: list = field(default_factory=list)       # {title, columns, rows, truncated}
    map: dict | None = None
    evidence: list = field(default_factory=list)     # where each statement comes from
    heuristic: bool = False           # true when it rests on geometry or thresholds, not on recorded values
    issues: int = 0
    duration_ms: int = 0

    def to_dict(self):
        return asdict(self)


def table(title, columns, rows, truncated=False):
    return {"title": title, "columns": list(columns), "rows": [list(r) for r in rows], "truncated": truncated}
