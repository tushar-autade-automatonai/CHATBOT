"""Cross-checks what the other agents found and states how far the answer can be trusted."""
from . import queries
from .base import Agent


class SupervisorAgent(Agent):
    key, name = "supervisor", "Supervisor Agent"
    role = "Verifies agents against each other and reports conflicts and confidence."

    def do_verify(self, task, shared):
        results = shared.get("results", [])
        facts = {(r.agent, k): v for r in results if r.status == "ok" for k, v in r.facts.items()}
        checks, conflicts = [], []
        orphan = facts.get(("electrical", "orphan"))
        if orphan is not None:
            again = queries.pole_counts(task)
            if task.params.get("category") is None:
                (checks if again["orphan"] == orphan else conflicts).append(
                    f"disconnected poles: list has {orphan:,}, a separate count gives {again['orphan']:,}")
        summary = facts.get(("database", "orphan"))
        if summary is not None and orphan is not None and task.params.get("category") is None and summary != orphan:
            conflicts.append(f"the summary counts {summary:,} disconnected poles and the electrical analysis {orphan:,}")
        isolated = facts.get(("electrical", "isolated_assets"))
        if isolated is not None and summary is not None and isolated != summary:
            checks.append(f"the network graph shows {isolated:,} isolated poles/DTCs against {summary:,} disconnected poles: "
                          "the graph also counts DTCs and ignores links that leave the selected area")
        failed = [r.agent for r in results if r.status == "failed"]
        if failed or conflicts:
            level, why = "low", "a step failed or two agents disagree"
        elif any(r.heuristic and (r.issues or r.action == "loading") for r in results):
            level, why = "medium", "some findings come from distances or thresholds and need checking"
        else:
            level, why = "high", "findings are direct database records"
        return self.result("verify", f"Confidence: **{level}** ({why})." + ("\nConflict: " + "; ".join(conflicts) if conflicts else ""),
                           facts={"confidence": level, "conflicts": len(conflicts)}, evidence=checks + conflicts)
