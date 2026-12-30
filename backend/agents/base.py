import logging
import time

from . import memory
from .schemas import Result, Task

log = logging.getLogger("msedcl.agents")


class Agent:
    key = ""
    name = ""
    role = ""
    writes = False          # only the correction agent may change data, and only through the audited edit service

    def run(self, action: str, task: Task, shared: dict) -> Result:
        """Run one action. A failure is reported as a failed step; it never aborts the other agents."""
        memory.busy(self.key, True)
        memory.emit({"type": "step", "agent": self.name, "action": action, "status": "running"})
        started = time.monotonic()
        try:
            result = getattr(self, "do_" + action)(task, shared)
        except Exception:
            log.exception("%s.%s failed", self.key, action)
            result = Result(self.key, action, status="failed", summary=f"{self.name} could not complete this step.")
        finally:
            memory.busy(self.key, False)
        result.duration_ms = int((time.monotonic() - started) * 1000)
        memory.emit({"type": "step", "agent": self.name, "action": action, "status": result.status, "ms": result.duration_ms})
        return result

    def result(self, action: str, summary: str = "", **kw) -> Result:
        return Result(self.key, action, summary=summary, **kw)
