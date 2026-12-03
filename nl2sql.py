"""
Schema-aware natural-language -> SQL engine for the MSEDCL database.

No external AI service needed: it maps words in the question to real tables,
columns and values (read from the live schema) and builds a parameterised
SELECT. Supports counts, group-bys, rankings, lists and avg/min/max/sum.
"""

import re
import logging
from sqlalchemy import text, inspect
from sqlalchemy.types import Numeric, Integer, Float, Boolean

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- entities
# key -> table, singular label, plural label, trigger keywords
ENTITIES = {
    "poles": ("pole_asset", "pole", "poles", ["pole", "poles"]),
    "substations": ("sub_stations", "substation", "substations",
                    ["substation", "substations", "sub station", "sub stations", "sub-station", "sub-stations"]),
    "transformers": ("distribution_transformer_master", "distribution transformer", "distribution transformers",
                     ["transformer", "transformers", "dtc", "dtcs"]),
    "feeders": ("feeders", "feeder", "feeders", ["feeder", "feeders"]),
    "feeder_pillars": ("feeder_pillar", "feeder pillar", "feeder pillars", ["feeder pillar", "feeder pillars"]),
    "lines": ("lines", "line", "lines", ["line", "lines"]),
    "connections": ("asset_connections", "connection", "connections", ["connection", "connections", "connected"]),
    "sites": ("sites", "site", "sites", ["site", "sites"]),
    "assets": ("assets", "asset", "assets", ["asset", "assets", "equipment"]),
    "switches": ("switch", "switch", "switches", ["switch", "switches"]),
    "circuit_breakers": ("circuit_breaker", "circuit breaker", "circuit breakers", ["circuit breaker", "circuit breakers", "breaker", "breakers"]),
    "meters": ("meter", "meter", "meters", ["meter", "meters"]),
    "users": ("auth_user", "user", "users", ["user", "users"]),
    "notifications": ("notifications", "notification", "notifications", ["notification", "notifications"]),
}

# organisational hierarchy: key -> (table, plural, trigger words)
ORGS = {
    "circle": ("circles", "circles", ["circle", "circles"]),
    "division": ("divisions", "divisions", ["division", "divisions"]),
    "sub_division": ("sub_divisions", "sub divisions", ["sub division", "sub divisions", "subdivision", "subdivisions", "sub-division", "sub-divisions"]),
    "region": ("regions", "regions", ["region", "regions"]),
    "zone": ("zones", "zones", ["zone", "zones"]),
}

# default "type"/"status"-like columns per table
DEFAULT_DIMS = {
    "assets": {"type": "asset_type_code", "types": "asset_type_code"},
    "pole_asset": {"type": "pole_type", "condition": "pole_condition", "height": "pole_height"},
    "asset_connections": {"type": "connection_type", "status": "connection_status", "voltage": "voltage_level"},
    "sub_stations": {"type": "breaker_type", "condition": "condition_rating", "status": "is_active"},
}

STOP = set("""a an the of in on at for to by per each every with and or is are was were be been has have had do does
how many much what which who whom whose where when show me list give tell display total number count there their
all any from into than then that this these those it its as about across under over between among s please can you
get find fetch need want see name names wise""".split())

RANK_DESC = {"most", "highest", "largest", "maximum", "max", "top", "biggest", "greatest", "more"}
RANK_ASC = {"least", "lowest", "fewest", "minimum", "min", "smallest", "bottom"}
AGG_WORDS = {"average": "AVG", "avg": "AVG", "mean": "AVG", "sum": "SUM", "maximum": "MAX", "max": "MAX",
             "highest": "MAX", "largest": "MAX", "biggest": "MAX", "minimum": "MIN", "min": "MIN",
             "lowest": "MIN", "smallest": "MIN"}

NUMWORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def _stem(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _has_phrase(q, phrase):
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", q) is not None


class NL2SQL:
    def __init__(self, engine):
        self.engine = engine
        self.insp = inspect(engine)
        self._cols = {}
        self._values = {}
        self._orgs = None
        self._textnum = {}

    # ------------------------------------------------------------- schema
    def columns(self, table):
        if table not in self._cols:
            try:
                self._cols[table] = {c["name"]: c["type"] for c in self.insp.get_columns(table)}
            except Exception:
                self._cols[table] = {}
        return self._cols[table]

    def _is_numeric(self, table, col):
        t = self.columns(table).get(col)
        if col == "id" or col.endswith("_id") or col.endswith("_by"):
            return False
        if isinstance(t, (Numeric, Integer, Float)) and not isinstance(t, Boolean):
            return True
        # text column that holds plain numbers (e.g. capacity_mva stored as varchar)
        if str(t).upper().startswith(("VARCHAR", "TEXT")):
            key = (table, col)
            if key not in self._textnum:
                try:
                    r = self._run(f'SELECT COUNT(*) FILTER (WHERE "{col}" ~ \'^\\s*[0-9]+(\\.[0-9]+)?\\s*$\'), COUNT("{col}") FROM {table}')[0]
                    self._textnum[key] = r[1] > 0 and r[0] / r[1] >= 0.95
                except Exception:
                    self._textnum[key] = False
            return self._textnum[key]
        return False

    def num_expr(self, table, col):
        t = self.columns(table).get(col)
        if isinstance(t, (Numeric, Integer, Float)):
            return f't."{col}"'
        return f'(CASE WHEN t."{col}" ~ \'^\\s*[0-9]+(\\.[0-9]+)?\\s*$\' THEN t."{col}"::numeric END)'

    def _run(self, sql, params=None):
        with self.engine.connect() as c:
            return c.execute(text(sql), params or {}).fetchall()

    def _soft_delete(self, table):
        cols = self.columns(table)
        for name in ("is_delete", "isDelete"):
            if name in cols:
                return f't."{name}" = false' if isinstance(cols[name], Boolean) else f't."{name}" = 0'
        return None

    def org_rows(self):
        if self._orgs is None:
            self._orgs = {}
            for key, (tbl, _, _) in ORGS.items():
                try:
                    self._orgs[key] = [(r[0], r[1]) for r in self._run(f'SELECT id, name FROM {tbl} WHERE name IS NOT NULL')]
                except Exception:
                    self._orgs[key] = []
        return self._orgs

    def cat_values(self, table):
        """Distinct values of low-cardinality text columns (cached)."""
        if table in self._values:
            return self._values[table]
        out = {}
        for col, typ in self.columns(table).items():
            if not str(typ).upper().startswith(("VARCHAR", "TEXT", "CHAR")):
                continue
            if any(k in col for k in ("name", "code", "remark", "address", "landmark", "url", "photo", "comment", "desc")):
                continue
            try:
                rows = self._run(f'SELECT DISTINCT "{col}" FROM {table} WHERE "{col}" IS NOT NULL LIMIT 31')
            except Exception:
                continue
            vals = [r[0] for r in rows if r[0] and len(str(r[0])) >= 3]
            if 0 < len(vals) <= 25:
                out[col] = vals
        self._values[table] = out
        return out

    # ---------------------------------------------------------- understanding
    def detect_entity(self, q):
        """Return (entity_key or org_key, kind) for the main subject of the question."""
        best = None
        for key, (_, _, _, kws) in ENTITIES.items():
            for kw in kws:
                m = re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", q)
                if m and (best is None or m.start() < best[0] or (m.start() == best[0] and len(kw) > best[2])):
                    best = (m.start(), key, len(kw))
        # "feeder pillar" should beat "feeder"
        if best:
            return best[1], "entity"
        first = None
        for key, (_, _, kws) in ORGS.items():
            for kw in kws:
                m = re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", q)
                if m and (first is None or m.start() < first[0] or (m.start() == first[0] and len(kw) > first[2])):
                    first = (m.start(), key, len(kw))
        if first:
            return first[1], "org"
        if re.search(r"asset type|types? of asset", q):
            return "assets", "entity"
        return None, None

    def org_path(self, table, key):
        """(joins, sql-expression) giving the `key` org id for rows of `table`, or None."""
        cols = self.columns(table)
        if f"{key}_id" in cols:
            return [], f"t.{key}_id"
        if table == "sites":
            base, joins = "t", []
        elif "site_id" in cols:
            base, joins = "si", ["LEFT JOIN sites si ON si.id = t.site_id"]
        else:
            return None
        parts = []
        for alias, tbl, fk in (("fe", "feeders", "feeder_id"), ("li", "lines", "line_id"), ("st", "sub_stations", "substation_id")):
            if f"{key}_id" in self.columns(tbl):
                joins.append(f"LEFT JOIN {tbl} {alias} ON {alias}.id = {base}.{fk}")
                parts.append(f"{alias}.{key}_id")
        if not parts:
            return None
        return joins, "COALESCE(" + ", ".join(parts) + ")"

    def org_dimension(self, q, ent_table):
        """Org level the question wants to group by (circle/division/...), if any."""
        cols = self.columns(ent_table)
        order = ["sub_division", "division", "circle", "region", "zone"]
        for key in order:
            for kw in ORGS[key][2]:
                if re.search(r"(?:by|per|each|every|wise|which|what)\s+" + re.escape(kw) + r"|" + re.escape(kw) + r"[- ]?wise|(?:top|bottom)\s+(?:\d+\s+|[a-z]+\s+)?" + re.escape(kw) + r"|" + re.escape(kw) + r"\s+(?:by|with|having|has|have)\b", q):
                    return key, self.org_path(ent_table, key) is not None
        return None, False

    def match_orgs(self, q, skip_key=None):
        """Org filters: names of circles/divisions/... mentioned in the question."""
        found = {}
        any_kw = any(_has_phrase(q, kw) for _, _, kws in ORGS.values() for kw in kws)
        for key, rows in self.org_rows().items():
            if key == skip_key:
                continue
            if any_kw and not any(_has_phrase(q, kw) for kw in ORGS[key][2]):
                continue
            ids, names = [], []
            for oid, name in rows:
                toks = [t for t in _words(name) if len(t) >= 4 and t not in
                        ("circle", "division", "zone", "region", "urban", "rural", "sub")]
                if toks and all(_has_phrase(q, t) for t in toks):
                    ids.append(oid)
                    names.append(name)
            if ids:
                found[key] = (ids, names)
        return found

    def value_filters(self, q, table, exclude_cols=()):
        filters = []
        for col, vals in self.cat_values(table).items():
            if col in exclude_cols:
                continue
            hit = [v for v in vals if _has_phrase(q, str(v).lower())]
            hit = [v for v in hit if not any(v != o and str(v).lower() in str(o).lower() for o in hit)]
            if hit:
                filters.append((col, hit))
        return filters

    def find_column(self, table, phrase_words, numeric=False, banned=()):
        """Fuzzy-match question words to a column of `table`."""
        cols = self.columns(table)
        words = {_stem(w) for w in phrase_words if w not in STOP and w not in banned}
        scored = []
        for col in cols:
            if numeric and not self._is_numeric(table, col):
                continue
            ctoks = [_stem(t) for t in col.lower().split("_") if t]
            hits = [t for t in ctoks if t in words and len(t) >= 3]
            if hits:
                scored.append((len(hits), -len(ctoks), col))
        if not scored:
            return None
        scored.sort(reverse=True)
        top = [c for c in scored if c[0] == scored[0][0]]
        if numeric and len(top) > 1:
            def filled(c):
                try:
                    return self._run(f'SELECT COUNT("{c[2]}") FROM {table}')[0][0]
                except Exception:
                    return 0
            top.sort(key=filled, reverse=True)
        return top[0][2]

    # ----------------------------------------------------------------- main
    def answer(self, question):
        q = question.lower().strip().rstrip("?.! ")
        q = re.sub(r"\s+", " ", q)

        ent_key, kind = self.detect_entity(q)
        if not ent_key:
            return None

        if kind == "org":
            tbl, plural, _ = ORGS[ent_key]
            label_sing, label_pl = ent_key.replace("_", " "), plural
            org_skip = ent_key
        else:
            tbl, label_sing, label_pl, _ = ENTITIES[ent_key]
            org_skip = None

        if not self.columns(tbl):
            return {"text": f"I can't find the **{label_pl}** table in this database.", "sql": None}

        words = _words(q)
        ent_words = set()
        for w in label_sing.split() + label_pl.split() + [ent_key]:
            ent_words.add(w)
            ent_words.add(_stem(w))

        where, params, notes = [], {}, []
        sd = self._soft_delete(tbl)
        if sd:
            where.append(sd)

        # --- org filters (e.g. "in jalna circle")
        joins = []
        matched = self.match_orgs(q, skip_key=org_skip)
        for okey, (ids, names) in matched.items():
            path = self.org_path(tbl, okey)
            if path is None:
                if len(matched) == 1:
                    return {"text": f"I don't have {okey.replace('_', ' ')} information for **{label_pl}**, so I can't filter them that way.", "sql": None}
                continue
            for j in path[0]:
                if j not in joins:
                    joins.append(j)
            where.append(f'{path[1]} = ANY(:org_{okey})')
            params[f"org_{okey}"] = ids
            notes.append(f"{okey.replace('_', ' ')}: {', '.join(names[:3])}")

        # --- group-by / ranking detection
        grp_col, grp_join, grp_label = None, "", None
        okey, ok = self.org_dimension(q, tbl)
        if okey and org_skip != okey:
            if not ok:
                return {"text": f"I don't have {okey.replace('_', ' ')} information for **{label_pl}**.", "sql": None}
            otbl = ORGS[okey][0]
            pj, pexpr = self.org_path(tbl, okey)
            for j in pj:
                if j not in joins:
                    joins.append(j)
            grp_join = f"LEFT JOIN {otbl} g ON g.id = {pexpr}"
            grp_col, grp_label = "g.name", okey.replace("_", " ")

        by_phrase = None
        m = re.search(r"(?:\bby|\bper|\beach|\bevery)\s+([a-z0-9 _-]+?)(?:\s+(?:in|for|of|with|where|having)\b|$)", q)
        if m:
            by_phrase = _words(m.group(1))
        m2 = re.search(r"([a-z0-9_]+)[- ]wise", q)
        if m2:
            by_phrase = (by_phrase or []) + [m2.group(1)]
        m3 = re.search(r"\b([a-z]+) types?\b|\btypes? of\b", q)
        type_word = bool(re.search(r"\btypes?\b", q))

        if not grp_col:
            dims = DEFAULT_DIMS.get(tbl, {})
            cand = None
            if by_phrase:
                for w in by_phrase:
                    if _stem(w) in dims or w in dims:
                        cand = dims.get(w) or dims.get(_stem(w))
                        break
                if not cand:
                    cand = self.find_column(tbl, by_phrase, banned=ent_words)
            elif type_word:
                cand = dims.get("type") or self.find_column(tbl, ["type"])
            elif re.search(r"\b(condition|status|ownership|category|voltage|district|class)\b", q) and re.search(r"\b(distribution|breakdown|split|show|list|each|types?)\b", q):
                w = re.search(r"\b(condition|status|ownership|category|voltage|district|class)\b", q).group(1)
                cand = dims.get(w) or self.find_column(tbl, [w], banned=ent_words)
            if cand and cand in self.columns(tbl):
                grp_col, grp_label = f't."{cand}"', cand.replace("_", " ")

        # --- aggregate over a numeric column (average/max/min/sum)
        agg = None
        for w in words:
            if w in AGG_WORDS:
                agg = AGG_WORDS[w]
                break
        num_col = None
        if agg:
            num_col = self.find_column(tbl, [w for w in words if w not in AGG_WORDS], numeric=True, banned=ent_words)
            if not num_col:
                agg = None

        # --- value filters (e.g. "good condition", "RSJ")
        skip = set()
        if grp_col and grp_col.startswith("t."):
            skip.add(grp_col[3:-1])
        for col, hit in self.value_filters(q, tbl, exclude_cols=skip):
            where.append(f't."{col}" = ANY(:v_{col})')
            params[f"v_{col}"] = hit
            notes.append(f"{col.replace('_', ' ')}: {', '.join(map(str, hit[:3]))}")

        cols = self.columns(tbl)
        if "is_active" in cols and re.search(r"\binactive\b", q):
            where.append("t.is_active = false"); notes.append("inactive")
        elif "is_active" in cols and re.search(r"\bactive\b", q) and not grp_col:
            where.append("t.is_active = true"); notes.append("active")

        fr = f"{tbl} t " + " ".join(joins)
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        flt = f" ({'; '.join(notes)})" if notes else ""

        # --- top N
        topn = 10
        mt = re.search(r"\btop\s+(\d+|" + "|".join(NUMWORDS) + r")\b", q)
        if mt:
            topn = int(mt.group(1)) if mt.group(1).isdigit() else NUMWORDS[mt.group(1)]
        ranking = any(w in RANK_DESC | RANK_ASC for w in words)
        asc = any(w in RANK_ASC for w in words)

        # ===================== build the query =====================
        if agg and num_col:
            fn = {"AVG": "average", "SUM": "total", "MAX": "maximum", "MIN": "minimum"}[agg]
            colname = num_col.replace("_", " ")
            ne = self.num_expr(tbl, num_col)
            if grp_col:
                sql = (f'SELECT {grp_col} AS label, ROUND({agg}({ne})::numeric, 2) AS value FROM {fr} {grp_join}'
                       f'{wsql} GROUP BY 1 HAVING {agg}({ne}) IS NOT NULL ORDER BY 2 {"ASC" if asc else "DESC"} LIMIT 15')
                rows = self._run(sql, params)
                if not rows:
                    return {"text": f"No data found for {fn} {colname} of {label_pl}.", "sql": sql}
                lines = [f"{fn.capitalize()} **{colname}** of {label_pl} by {grp_label}{flt}:\n"]
                lines += [f"• **{r[0] or 'Unknown'}:** {r[1]:,}" for r in rows]
                return {"text": "\n".join(lines), "sql": self._fmt(sql, params)}
            sql = f'SELECT ROUND({agg}({ne})::numeric, 2), COUNT({ne}) FROM {fr}{wsql}'
            val, n = self._run(sql, params)[0]
            if val is None:
                return {"text": f"There is no recorded **{colname}** data for {label_pl}{flt}.", "sql": self._fmt(sql, params)}
            return {"text": f"The {fn} **{colname}** of {label_pl}{flt} is **{val:,}** (based on {n:,} records).", "sql": self._fmt(sql, params)}

        if grp_col:
            order = "ASC" if asc else "DESC"
            limit = topn if (ranking and mt) else (1 if ranking and re.search(r"\b(which|what)\b", q) else 15)
            if ranking and not mt and limit == 1:
                limit = 3  # show the winner plus context
            sql = (f'SELECT {grp_col} AS label, COUNT(*) AS n FROM {fr} {grp_join}{wsql} '
                   f'GROUP BY 1 ORDER BY 2 {order} LIMIT {limit}')
            rows = self._run(sql, params)
            total_sql = f'SELECT COUNT(*) FROM {fr}{wsql}'
            total = self._run(total_sql, params)[0][0]
            if not rows:
                return {"text": f"No {label_pl} found{flt}.", "sql": self._fmt(sql, params)}
            if ranking:
                head = f"{'Fewest' if asc else 'Most'} {label_pl} by {grp_label}{flt}:\n"
            else:
                head = f"**{total:,}** {label_pl}{flt} by {grp_label}:\n"
            lines = [head] + [f"• **{r[0] if r[0] not in (None, '') else 'Unknown'}:** {r[1]:,}" for r in rows]
            return {"text": "\n".join(lines), "sql": self._fmt(sql, params)}

        # list intent?
        wants_list = re.search(r"\b(list|show|display|give|names?|which|what are|who)\b", q) and not re.search(r"\b(how many|count|number of|total)\b", q)
        if wants_list:
            namecol = next((c for c in ("name", "display_name", "dtc_name", "nin", "code", "username", "title") if c in cols), "id")
            extra = [c for c in ("code", "voltage_level", "capacity_mva", "pole_type", "pole_condition", "district",
                                 "connection_type", "connection_status", "asset_type_code", "is_active") if c in cols and c != namecol][:3]
            sel = ", ".join(f't."{c}"' for c in [namecol] + extra)
            sql = f'SELECT {sel} FROM {fr}{wsql} ORDER BY 1 LIMIT 15'
            rows = self._run(sql, params)
            total = self._run(f'SELECT COUNT(*) FROM {fr}{wsql}', params)[0][0]
            if not rows:
                return {"text": f"No {label_pl} found{flt}.", "sql": self._fmt(sql, params)}
            lines = [f"Found **{total:,}** {label_pl}{flt}. Showing {len(rows)}:\n"]
            for r in rows:
                main = r[0] if r[0] not in (None, "") else "(unnamed)"
                rest = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in zip(extra, r[1:]) if v not in (None, "") and v != r[0])
                lines.append(f"• **{main}**" + (f" — {rest}" if rest else ""))
            return {"text": "\n".join(lines), "sql": self._fmt(sql, params)}

        # default: count
        sql = f'SELECT COUNT(*) FROM {fr}{wsql}'
        n = self._run(sql, params)[0][0]
        noun = label_sing if n == 1 else label_pl
        return {"text": f"There {'is' if n == 1 else 'are'} **{n:,}** {noun}{flt}" + (" (excluding deleted records)." if sd else "."),
                "sql": self._fmt(sql, params)}

    @staticmethod
    def _fmt(sql, params):
        s = re.sub(r"\s+", " ", sql)
        for k, v in params.items():
            s = s.replace(f":{k}", repr(v))
        return s


SUGGESTIONS = (
    "I couldn't work out what you're asking about. I can answer questions about "
    "**poles, substations, transformers, feeders, lines, connections, sites, assets, users** and the "
    "**circle / division / region / zone** hierarchy. For example:\n\n"
    "• How many poles are there in Jalna circle?\n"
    "• Show substations by circle\n"
    "• Which circle has the most poles?\n"
    "• Average pole height\n"
    "• Pole types distribution\n"
    "• List divisions in Jalna circle\n"
    "• Connections by status"
)
