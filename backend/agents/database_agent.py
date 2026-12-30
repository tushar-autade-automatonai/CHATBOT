"""Counts, inventories, data-quality findings and change history. Read-only."""
from .. import db, edits
from ..dq import engine
from . import queries
from .base import Agent
from .schemas import table


class DatabaseAgent(Agent):
    key, name = "database", "Database Intelligence Agent"
    role = "Counts, DTC and pole records, missing values, duplicates and change history (read-only SQL)."

    def do_summary(self, task, shared):
        c = queries.pole_counts(task)
        return self.result("summary", f"{c['poles']:,} poles ({c['ht']:,} HT, {c['lt']:,} LT, {c['ht_lt']:,} HT+LT), "
                                      f"{c['dtcs']:,} DTCs and {c['feeders']:,} feeders with poles; {c['orphan']:,} poles have no connection at all.",
                           facts=c, evidence=["pole_asset joined to sites; deleted records excluded"])

    def do_dtc_size(self, task, shared):
        n = task.params["min_lt"]
        cols, rows, cut = queries.dtcs(task, min_lt=n)
        return self.result("dtc_size", f"{len(rows):,} DTCs have more than {n} LT poles.", facts={"dtcs_over": len(rows)},
                           tables=[table(f"DTCs with more than {n} LT poles", cols, rows, cut)],
                           evidence=["LT and HT+LT poles assigned to each DTC (sites.dtc_id)"])

    def do_data_issues(self, task, shared):
        filters = {task.kind: task.scope_id} if task.kind in ("substation", "feeder") else {}
        if task.kind == "dtc":
            return self.result("data_issues", "Data-quality filters stop at feeder level, so this step was not run.", status="skipped")
        s = engine.summary(filters, table=["pole_asset", "sites", "distribution_transformer_master"])
        found = [f for f in s["findings"] if f["confirmed"]]
        t = s["totals"]
        return self.result("data_issues", f"Data checks on poles, sites and DTCs: {t['missing']:,} missing mandatory values, "
                                          f"{t['incorrect']:,} incorrect values, {t['duplicates']:,} duplicates, "
                                          f"{t['reference_errors']:,} hierarchy or reference errors.",
                           facts={k: t[k] for k in ("missing", "incorrect", "duplicates", "reference_errors")},
                           issues=sum(f["count"] for f in found),
                           tables=[table("Data-quality findings", ["Table", "Attribute", "Severity", "Records", "Reason"],
                                         [[f["table"], f["column"], f["severity"], f["count"], f["reason"]] for f in found])],
                           evidence=[f"Excel data model ({s['model']}) and database rules, run as SQL"])

    def do_previous_records(self, task, shared):
        rows = db.records("""SELECT l.changed_at, l.asset_id, l.asset_nin, c.field_name, c.old_value, c.new_value, l.changed_by_username, l.source
                             FROM asset_log_changes c JOIN asset_logs l ON l.id = c.log_id
                             ORDER BY l.changed_at DESC, c.id DESC""", limit=300)
        total = db.scalar("SELECT count(*) FROM asset_log_changes")
        try:
            mine = edits.history(limit=50)
        except Exception:
            mine = []
        cols = ["changed_at", "asset_id", "asset_nin", "field_name", "old_value", "new_value", "changed_by_username", "source"]
        return self.result("previous_records",
                           f"The application's change log holds {total:,} earlier field changes; the newest {len(rows)} are listed. "
                           f"This assistant has recorded {len(mine)} audited changes of its own.",
                           facts={"logged_changes": total}, tables=[table("Previous and new values", cols, [[r[c] for c in cols] for r in rows], total > len(rows))],
                           evidence=["asset_logs and asset_log_changes (whole network, not filtered by scope)", "gis_audit history"])
