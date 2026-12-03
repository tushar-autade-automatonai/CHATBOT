#!/usr/bin/env python3
"""
sql_to_readable.py — turn a MySQL / phpMyAdmin .sql dump into readable output.

Usage:
    python sql_to_readable.py DB-5_1.sql
    python sql_to_readable.py DB-5_1.sql --outdir readable/

Produces:
    <outdir>/schema.md        human-readable table + column listing
    <outdir>/<table>.csv      one CSV per table that had INSERT rows
"""

import argparse
import csv
import os
import re
import sys

# ---------------------------------------------------------------- tokenising


def strip_noise(text):
    """Remove comments and MySQL conditional-execution wrappers."""
    text = re.sub(r"/\*!\d+\s?(.*?)\*/", r"\1", text, flags=re.S)  # /*!40101 ... */
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)              # block comments
    text = re.sub(r"^\s*--.*$", "", text, flags=re.M)              # -- comments
    text = re.sub(r"^\s*#.*$", "", text, flags=re.M)               # # comments
    return text


def split_statements(text):
    """Split on ';' while respecting quotes, backticks and backslash escapes."""
    out, buf, quote, escaped = [], [], None, False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"`":
            quote = ch
            buf.append(ch)
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def split_top_level(s, sep=","):
    """Split a string on `sep`, ignoring separators inside quotes or parens."""
    parts, buf, depth, quote, escaped = [], [], 0, None, False
    for ch in s:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"`":
            quote = ch
            buf.append(ch)
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())
    return parts


def unquote(name):
    return name.strip().strip("`\"[]'")


# ------------------------------------------------------------------ parsing

CONSTRAINT_WORDS = (
    "primary key", "unique key", "unique", "key ", "index ",
    "constraint", "foreign key", "fulltext", "spatial", "check",
)


def parse_create_table(stmt):
    m = re.match(
        r"CREATE\s+(?:TEMPORARY\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([^\s(]+)\s*\((.*)\)[^)]*$",
        stmt, flags=re.S | re.I,
    )
    if not m:
        return None
    table = unquote(m.group(1))
    columns, keys = [], []

    for piece in split_top_level(m.group(2)):
        low = piece.lower()
        if any(low.startswith(w) for w in CONSTRAINT_WORDS):
            keys.append(" ".join(piece.split()))
            continue
        cm = re.match(r"([`\"\[]?[\w$]+[`\"\]]?)\s+(.*)", piece, flags=re.S)
        if not cm:
            continue
        name, rest = unquote(cm.group(1)), " ".join(cm.group(2).split())
        tm = re.match(r"([\w]+(?:\s*\([^)]*\))?(?:\s+unsigned)?)", rest, flags=re.I)
        coltype = tm.group(1) if tm else rest
        nullable = "NO" if re.search(r"\bnot\s+null\b", rest, re.I) else "YES"
        dm = re.search(r"\bdefault\s+('(?:[^']|'')*'|[^\s,]+)", rest, re.I)
        default = dm.group(1) if dm else ""
        extra = []
        if re.search(r"auto_increment", rest, re.I):
            extra.append("auto_increment")
        cm2 = re.search(r"comment\s+'((?:[^']|'')*)'", rest, re.I)
        comment = cm2.group(1).replace("''", "'") if cm2 else ""
        columns.append({
            "name": name, "type": coltype, "null": nullable,
            "default": default, "extra": " ".join(extra), "comment": comment,
        })
    return {"table": table, "columns": columns, "keys": keys}


def parse_values_tuple(s):
    """Parse one `(a, 'b', NULL)` row body into a list of Python values."""
    vals, buf, quote, escaped = [], [], None, False
    for ch in s:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote and ch == "\\":
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
            continue
        if ch in "'\"":
            quote = ch
            continue
        if ch == ",":
            vals.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    vals.append("".join(buf).strip())
    return ["" if v.upper() == "NULL" else v for v in vals]


def parse_insert(stmt):
    m = re.match(
        r"(?:INSERT|REPLACE)\s+(?:\w+\s+)*INTO\s+([^\s(]+)\s*(\(([^)]*)\))?\s*VALUES\s*(.*)$",
        stmt, flags=re.S | re.I,
    )
    if not m:
        return None
    table = unquote(m.group(1))
    cols = [unquote(c) for c in split_top_level(m.group(3))] if m.group(3) else None
    rows = []
    for chunk in split_top_level(m.group(4).strip()):
        chunk = chunk.strip()
        if chunk.startswith("(") and chunk.endswith(")"):
            rows.append(parse_values_tuple(chunk[1:-1]))
    return {"table": table, "columns": cols, "rows": rows}


COPY_RE = re.compile(r"^COPY\s+(\S+)\s*\(([^)]*)\)\s+FROM\s+stdin;?\s*$", re.I)
_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "\\": "\\"}


def _copy_field(s):
    if s == "\\N":
        return ""
    if "\\" not in s:
        return s
    out, i = [], 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            out.append(_ESC.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def extract_copy_blocks(raw):
    """Remove PostgreSQL COPY data blocks from the dump; return (rest, data)."""
    data, kept, cur = {}, [], None
    for line in raw.split("\n"):
        if cur is not None:
            if line == "\\.":
                cur = None
            else:
                cur["rows"].append([_copy_field(v) for v in line.split("\t")])
            continue
        m = COPY_RE.match(line)
        if m:
            table = unquote(m.group(1))
            cols = [unquote(c) for c in m.group(2).split(",")]
            cur = data.setdefault(table, {"columns": cols, "rows": []})
            continue
        kept.append(line)
    return "\n".join(kept), data


# ------------------------------------------------------------------- output


def write_schema(tables, data, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Database schema\n\n")
        f.write(f"{len(tables)} table(s) found.\n\n")
        for name in sorted(tables):
            t = tables[name]
            n = len(data.get(name, {}).get("rows", []))
            f.write(f"## {name}\n\n")
            f.write(f"Rows in dump: {n}\n\n")
            f.write("| Column | Type | Null | Default | Extra | Comment |\n")
            f.write("|---|---|---|---|---|---|\n")
            for c in t["columns"]:
                f.write("| {name} | {type} | {null} | {default} | {extra} | {comment} |\n"
                        .format(**{k: (v or "").replace("|", "\\|") for k, v in c.items()}))
            if t["keys"]:
                f.write("\nKeys and constraints:\n\n")
                for k in t["keys"]:
                    f.write(f"- {k}\n")
            f.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sqlfile")
    ap.add_argument("--outdir", default="readable")
    ap.add_argument("--encoding", default="utf-8")
    args = ap.parse_args()

    with open(args.sqlfile, "r", encoding=args.encoding, errors="replace") as f:
        raw = f.read()

    # PostgreSQL pg_dump: pull out COPY ... FROM stdin data blocks first
    raw, copy_data = extract_copy_blocks(raw)
    text = strip_noise(raw)

    tables, data = {}, {}
    for name, d in copy_data.items():
        data[name] = d
    for stmt in split_statements(text):
        head = stmt.lstrip()[:12].upper()
        if head.startswith("CREATE"):
            parsed = parse_create_table(stmt)
            if parsed:
                tables[parsed["table"]] = parsed
        elif head.startswith(("INSERT", "REPLACE")):
            parsed = parse_insert(stmt)
            if parsed:
                d = data.setdefault(parsed["table"], {"columns": parsed["columns"], "rows": []})
                if d["columns"] is None:
                    d["columns"] = parsed["columns"]
                d["rows"].extend(parsed["rows"])

    if not tables and not data:
        sys.exit("No CREATE TABLE or INSERT statements found — is this a SQL dump?")

    os.makedirs(args.outdir, exist_ok=True)
    write_schema(tables, data, os.path.join(args.outdir, "schema.md"))

    for name, d in data.items():
        cols = d["columns"] or [c["name"] for c in tables.get(name, {}).get("columns", [])]
        if not cols and d["rows"]:
            cols = [f"col{i+1}" for i in range(len(d["rows"][0]))]
        with open(os.path.join(args.outdir, f"{name}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(d["rows"])

    print(f"Schema written to {args.outdir}/schema.md")
    for name in sorted(tables):
        n = len(data.get(name, {}).get("rows", []))
        print(f"  {name}: {len(tables[name]['columns'])} columns, {n} rows")
    for name in sorted(set(data) - set(tables)):
        print(f"  {name}: (no CREATE TABLE found), {len(data[name]['rows'])} rows")


if __name__ == "__main__":
    main()
