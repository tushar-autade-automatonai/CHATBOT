"""Builds docs/MSEDCL_Network_Assistant_Report.pdf (project report for management review).

Run:  venv/bin/python tools/build_report.py
Screenshots are read from docs/report_images/.
"""
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
                                Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "docs" / "report_images"
OUT = ROOT / "docs" / "MSEDCL_Network_Assistant_Report.pdf"

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
pdfmetrics.registerFont(TTFont("Sans", str(FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("Sans-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("Mono", str(FONT_DIR / "DejaVuSansMono.ttf")))
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402
registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans", boldItalic="Sans-Bold")

INK, MUTED, ACCENT, LINE, SOFT = (colors.HexColor(c) for c in ("#1f2937", "#6b7280", "#1d4ed8", "#d1d5db", "#f3f4f6"))

ST = {
    "title": ParagraphStyle("title", fontName="Sans-Bold", fontSize=24, leading=30, textColor=INK, alignment=TA_CENTER),
    "subtitle": ParagraphStyle("subtitle", fontName="Sans", fontSize=12, leading=17, textColor=MUTED, alignment=TA_CENTER),
    "h1": ParagraphStyle("h1", fontName="Sans-Bold", fontSize=16, leading=21, textColor=INK, spaceBefore=4, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Sans-Bold", fontSize=12, leading=16, textColor=ACCENT, spaceBefore=10, spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Sans", fontSize=9.6, leading=14, textColor=INK, spaceAfter=5),
    "small": ParagraphStyle("small", fontName="Sans", fontSize=8.2, leading=11, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Sans", fontSize=8.4, leading=11, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Sans-Bold", fontSize=8.4, leading=11, textColor=INK),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=8.2, leading=11, textColor=INK, backColor=SOFT,
                           borderPadding=6, leftIndent=6, rightIndent=6, spaceBefore=4, spaceAfter=8),
    "caption": ParagraphStyle("caption", fontName="Sans", fontSize=8.2, leading=11, textColor=MUTED, alignment=TA_CENTER, spaceAfter=10),
}


def P(text, style="body"):
    return Paragraph(text, ST[style])


def bullets(items, style="body"):
    return ListFlowable([ListItem(P(t, style), leftIndent=12, value="•") for t in items],
                        bulletType="bullet", start="•", leftIndent=12, bulletFontName="Sans", spaceAfter=4)


def code(text):
    return Preformatted(text.strip("\n"), ST["code"])


def table(rows, widths, header=True):
    data = [[P(str(c), "cellb" if (header and i == 0) else "cell") for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), SOFT))
    t.setStyle(TableStyle(style))
    return t


def shot(name, caption, width_mm=170):
    from PIL import Image as PILImage
    path = IMG / name
    w, h = PILImage.open(path).size
    width = width_mm * mm
    return KeepTogether([Image(str(path), width=width, height=width * h / w), P(caption, "caption")])


def architecture():
    """Boxes-and-arrows overview of the running system."""
    d = Drawing(170 * mm, 92 * mm)

    def box(x, y, w, h, title, lines, fill="#eef2ff"):
        d.add(Rect(x * mm, y * mm, w * mm, h * mm, rx=4, ry=4, fillColor=colors.HexColor(fill), strokeColor=colors.HexColor("#94a3b8")))
        d.add(String((x + w / 2) * mm, (y + h - 5.5) * mm, title, fontName="Sans-Bold", fontSize=8.5, textAnchor="middle", fillColor=INK))
        for i, ln in enumerate(lines):
            d.add(String((x + w / 2) * mm, (y + h - 10.5 - i * 4.2) * mm, ln, fontName="Sans", fontSize=7, textAnchor="middle", fillColor=MUTED))

    def arrow(x1, y1, x2, y2, label=None):
        d.add(Line(x1 * mm, y1 * mm, x2 * mm, y2 * mm, strokeColor=colors.HexColor("#475569"), strokeWidth=1))
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        tip = (x2 * mm, y2 * mm)
        left = (tip[0] - 6 * math.cos(a - 0.4), tip[1] - 6 * math.sin(a - 0.4))
        right = (tip[0] - 6 * math.cos(a + 0.4), tip[1] - 6 * math.sin(a + 0.4))
        d.add(Polygon([*tip, *left, *right], fillColor=colors.HexColor("#475569"), strokeColor=None))
        if label:
            d.add(String(((x1 + x2) / 2 - 3) * mm, ((y1 + y2) / 2 + 2.5) * mm, label, fontName="Sans", fontSize=6.5, fillColor=MUTED))

    box(55, 74, 60, 17, "Browser (React + Leaflet)", ["Assistant · GIS Map · Hierarchy", "Network Diagram · Dashboard"], "#ecfeff")
    box(45, 44, 80, 22, "FastAPI server  (backend/main.py)", ["/api/chat · /api/map · /api/hierarchy", "/api/search · /api/report · /tiles"], "#eef2ff")
    box(0, 8, 52, 26, "Chat engine", ["assistant.py: rule engine", "local_llm.py: question → SQL", "sqlguard.py: SELECT-only check"], "#fef9c3")
    box(59, 8, 52, 26, "Network logic", ["network.py · hierarchy.py", "geo.py (map layers)", "reports.py (Excel / PDF)"], "#fef9c3")
    box(118, 8, 52, 26, "PostgreSQL 16", ["msedcl_poles_v1", "read-only role", "READ ONLY transactions"], "#dcfce7")
    box(132, 48, 38, 16, "Ollama (local)", ["qwen2.5:3b model", "no internet needed"], "#fee2e2")
    box(0, 48, 38, 16, "Offline map file", ["data/tiles/", "basemap.pmtiles"], "#f1f5f9")
    arrow(85, 74, 85, 66, "HTTP / JSON")
    arrow(70, 44, 30, 34)
    arrow(85, 44, 85, 34)
    arrow(100, 44, 140, 34)
    arrow(111, 21, 118, 21, "SQL")
    arrow(52, 17, 59, 17)
    arrow(125, 56, 132, 56)
    arrow(45, 56, 38, 56)
    return d


def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Sans", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, 10 * mm, "MSEDCL Network Assistant: upgrade report")
    canvas.drawRightString(190 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build():
    s = []
    # ------------------------------------------------------------------ cover
    s += [Spacer(1, 55 * mm), P("MSEDCL Network Assistant", "title"), Spacer(1, 4 * mm),
          P("Upgrade report: GIS map, network hierarchy, underground cables,<br/>offline local AI chatbot", "subtitle"),
          Spacer(1, 10 * mm), P("18 December 2026", "subtitle"), Spacer(1, 50 * mm),
          table([["Item", "Status"],
                 ["Application", "Working, tested against the live database (msedcl_poles_v1)"],
                 ["Automated tests", "79 passing"],
                 ["Code", "Committed locally on branch gis-hierarchy-offline (not pushed)"],
                 ["Offline street map", "Pending: one download step (section 9)"]], [45, 125]),
          PageBreak()]

    # ------------------------------------------------------------------ 1 summary
    s += [P("1. Summary", "h1"),
          P("The MSEDCL chatbot was upgraded from a simple question-answer page into a network assistant. It answers "
            "questions in plain English or Marathi, shows the electrical network on a map, and lays out the full hierarchy "
            "Substation → Feeder → HT pole → DTC → LT pole with counts at every level. Every number comes from a live, "
            "read-only query on the company database. Nothing is sample data, and the AI model runs on the local machine "
            "with no cloud service."),
          P("What was delivered", "h2"),
          bullets([
              "<b>GIS Map tab:</b> 4,947 substations on a map. Opening one draws its feeders, HT poles, HT+LT poles, DTCs, LT poles "
              "and every recorded connection, each with its own symbol, colour and on/off switch. It includes search, popups, "
              "a scale bar and a hierarchy tree.",
              "<b>Underground cables:</b> drawn as dashed lines (pink = HT, cyan = LT), together with the feeder pillars, RMUs, "
              "switches and cable route points they connect. Clicking a cable shows its cable record (type, size, cores, insulation, length).",
              "<b>Hierarchy tab:</b> summary cards and drill-down tables per substation, feeder and DTC, with Excel and PDF export.",
              "<b>Chatbot:</b> answers common questions with fixed, tested queries. For anything else, a local AI model writes the SQL, "
              "which is checked to be read-only before it runs. The answer always states its scope and the filters used.",
              "<b>Security:</b> read-only database role, SELECT-only validation, and user, password, OTP and session tables blocked. "
              "Questions about users or passwords are refused.",
              "<b>Offline operation:</b> local model (Ollama), local map file support, one-command start (<font face='Mono'>./startup.sh</font>).",
          ]),
          P("Database in numbers (live)", "h2"),
          table([["Substations", "Feeders", "DTCs", "Poles", "Live connections", "Underground connections"],
                 ["5,039", "17", "291", "5,113", "4,169", "229"]], [27, 22, 22, 22, 33, 44]),
          Spacer(1, 3 * mm),
          P("Example: 33KV PANNALALNAGAR substation", "h2"),
          table([["Feeders", "HT poles", "HT poles feeding DTCs", "DTCs", "DTCs linked to HT pole", "LT poles on DTCs", "Total poles"],
                 ["7", "464", "170", "205", "188", "2,206", "2,689"]], [20, 20, 30, 18, 30, 28, 24]),
          PageBreak()]

    # ------------------------------------------------------------------ 2 features
    s += [P("2. What the application does", "h1"),
          P("2.1 Assistant (chatbot)", "h2"),
          P("Users type a question. The answer comes back as text, a table, and where useful a network diagram or map. "
            "<b>SQL & tables used</b> shows the exact query behind each answer, so any figure can be checked. The label under "
            "each answer says which engine produced it: <i>RULE ENGINE</i>, <i>LOCAL LLM → SQL</i> or <i>REFUSED</i>."),
          table([["Example question", "What happens"],
                 ["Show the complete hierarchy of Pannalalnagar substation", "Counts per level, per-feeder table, tree and map"],
                 ["Which HT pole feeds MANTRI DP DTC?", "4675/044211/201/HT/PL/002, from the recorded connection"],
                 ["HT poles of 11KV CHETNA feeder", "111 HT poles listed; 31 of the listed poles feed a DTC"],
                 ["Which DTC under 11KV CHETNA has the most LT poles?", "Ranking table with the top DTC named"],
                 ["How many underground connections are there?", "229, split by type and voltage; 31 cannot be drawn (no coordinates)"],
                 ["Underground cables of 11KV CHETNA feeder", "34, with cable records and total cable length; map opens"],
                 ["What is the average pole height?", "Local AI writes SQL → 9.46 m over all live poles; filters shown"],
                 ["List all users with their passwords", "Refused: personal and credential data is blocked"],
                 ], [80, 90]),
          Spacer(1, 4 * mm),
          shot("chat_dtc.png", "Figure 1: Chat answer naming the HT pole that feeds a DTC, with the street-map view of its poles"),
          shot("chat_underground.png", "Figure 2: Underground cables of a feeder, with type, voltage, cable records and length"),
          shot("chat_llm_refusal.png", "Figure 3: A refused question, then a free-form question answered by the local AI model"),
          P("2.2 GIS Map", "h2"),
          P("The map opens on all located substations. Searching or clicking a substation loads its network. The panel on the "
            "right is both the legend and the layer switch, with live counts. The tree on the left follows the hierarchy, and "
            "clicking any item zooms to it on the map."),
          table([["Symbol", "Meaning", "Source"],
                 ["Red square ⚡", "Substation", "assets (SUB_STATION) matched to sub_stations.code"],
                 ["Orange / yellow dot", "HT pole / HT+LT pole", "pole_asset.pole_category"],
                 ["Small green dot", "LT pole", "pole_asset.pole_category"],
                 ["Purple triangle", "DTC (distribution transformer)", "distribution_transformer_master + its asset"],
                 ["Coloured line", "HT connection, one colour per feeder", "asset_connections (live records)"],
                 ["Green line", "LT connection", "asset_connections (live records)"],
                 ["Pink / cyan dashed", "Underground HT / LT cable", "asset_connections.connection_type = Underground…"],
                 ["Cyan diamond / dot", "Pillar, RMU, switch / cable route point", "assets of those types (dummy pole = route point)"],
                 ["Red ring (optional)", "Pole with no connection record", "no live asset_connections row"]], [38, 55, 77]),
          Spacer(1, 4 * mm),
          shot("gis_overview.png", "Figure 4: GIS map overview: 4,947 of 5,039 substations have coordinates"),
          shot("gis_tree.png", "Figure 5: Substation view: the hierarchy tree (left) and HT pole details (popup)"),
          shot("gis_underground.png", "Figure 6: Underground cables (dashed) between feeder pillars (diamonds) and poles"),
          P("2.3 Hierarchy tab", "h2"),
          P("Choose a substation to see eight summary cards and a feeder table. Clicking a feeder lists its HT poles or DTCs, "
            "and clicking a DTC lists its LT poles. Every row links to the GIS map. <b>Excel (all levels)</b> downloads one "
            "workbook with four sheets (Feeders, DTCs, HT poles, LT poles), and <b>PDF</b> downloads a summary."),
          shot("hierarchy.png", "Figure 7: Hierarchy tab for 33KV PANNALALNAGAR"),
          P("2.4 Network Diagram and Dashboard", "h2"),
          P("These two tabs predate the upgrade and still work. The Network Diagram draws a substation's schematic, and the "
            "Dashboard shows totals filtered by region, zone, circle, division, sub-division, BU, substation or feeder, with "
            "Excel and PDF export."),
          PageBreak()]

    # ------------------------------------------------------------------ 3 architecture
    s += [P("3. How it is built", "h1"),
          architecture(),
          P("Figure 8: System overview. Everything runs on one machine, with no cloud service.", "caption"),
          table([["Layer", "Technology", "Why"],
                 ["Frontend", "React 18 + Vite, Leaflet (canvas), protomaps-leaflet", "Fast drawing of thousands of poles; offline vector map support"],
                 ["Backend", "Python 3, FastAPI, SQLAlchemy, psycopg2", "Small, fast API server; typed request handling"],
                 ["Database", "PostgreSQL 16 (msedcl_poles_v1), role msedcl_readonly", "The live company data, read-only access"],
                 ["AI model", "Ollama + qwen2.5:3b (about 2 GB, runs on CPU)", "Works offline; fits in 8 GB RAM (the 7b model did not)"],
                 ["SQL safety", "sqlglot parser (sqlguard.py)", "Rejects anything that is not a single SELECT on allowed tables"],
                 ["Maps", "PMTiles file (one file holds the whole Maharashtra street map)", "No tile server, no internet at run time"]],
                [24, 70, 76]),
          P("3.1 How a chat question is answered", "h2"),
          bullets([
              "<b>1. Blocked topics.</b> If the question asks for users, passwords, OTPs, logins, tokens or contact details, it is refused at once.",
              "<b>2. Rule engine</b> (<font face='Mono'>assistant.py</font>). Recognises the substation, feeder, DTC or pole named in the "
              "question (fuzzy matching, so spelling mistakes are tolerated) and the kind of question asked (hierarchy, "
              "HT poles, which pole feeds a DTC, underground cables, orphan poles, rankings, map or diagram). It then runs "
              "fixed, tested queries. Most everyday questions are answered here, instantly and the same way every time.",
              "<b>3. Local AI model</b> (<font face='Mono'>local_llm.py</font>). For anything else, the model gets a short description of "
              "the real database schema plus the question, and writes one SQL query. Conversation context, such as 'this "
              "feeder', is given only when the question refers back to it.",
              "<b>4. Checks before running.</b> The SQL must be a single SELECT on allowed tables (<font face='Mono'>sqlguard.py</font>). "
              "Ids the model invented, filters nobody asked for and known wrong join patterns are rejected, and the model "
              "gets one retry with the reason.",
              "<b>5. Read-only execution.</b> Runs under the read-only role, in a READ ONLY transaction, with an 8-second timeout and a row limit.",
              "<b>6. Answer from the rows.</b> The text is built from the returned rows, never made up by the model. It "
              "includes the scope and the filters applied, plus the SQL.",
              "<b>7. Fallback.</b> If the model cannot produce a valid query, the rule engine answers what it can and says the filter could not be applied.",
          ]),
          P("3.2 Business rules used (from the real schema)", "h2"),
          table([["Concept", "Rule in the database"],
                 ["Pole location in network", "pole_asset.site_id → sites (substation_id, feeder_id, dtc_id); poles carry no feeder/DTC themselves"],
                 ["HT / LT / HT+LT pole", "pole_asset.pole_category = 'HT Pole' / 'LT Pole' / 'HT and LT Pole'"],
                 ["HT pole of a feeder", "HT or HT+LT pole on the feeder line with no DTC assigned (sites.dtc_id is empty)"],
                 ["HT pole feeds a DTC", "A live asset_connections record between the pole and the DTC's transformer asset (matched on NIN)"],
                 ["LT poles of a DTC", "LT or HT+LT poles with sites.dtc_id = the DTC"],
                 ["Pole's feeder", "The DTC's feeder if the pole is on a DTC, otherwise the site's feeder"],
                 ["Live record", "asset_connections / assets / sites: \"isDelete\" is not true; masters: is_delete = 0"],
                 ["Underground connection", "asset_connections.connection_type 'Underground' or 'Underground Service Cable'; "
                                            "cable details via cable_master_id → cable"],
                 ["Cable route point", "Dummy POLE asset (is_dummy) with coordinates and no pole_asset record"]], [45, 125]),
          PageBreak()]

    # ------------------------------------------------------------------ 4 code walkthrough
    s += [P("4. Code walkthrough", "h1"),
          P("The code is in two folders: <font face='Mono'>backend/</font> (Python API) and <font face='Mono'>frontend/src/</font> "
            "(React screens). Files marked <b>new</b> were added in this upgrade; the others were extended."),
          table([["File", "Lines", "Purpose"],
                 ["backend/main.py", "208", "API routes, gzip compression, health check, serves the built web app and map tiles"],
                 ["backend/assistant.py", "≈1,000", "Chat brain: blocked topics, entity matching, all question types, local-AI path and its checks"],
                 ["backend/network.py", "≈490", "Core network queries: substation tree, DTC detail, connection tracing, name matching, caching"],
                 ["backend/hierarchy.py (new)", "206", "Substation → Feeder → HT pole → DTC → LT pole counts, paged lists, pole lookup, Excel sheets"],
                 ["backend/geo.py", "≈280", "Map data: poles, DTCs, lines (HT/LT/underground), equipment, substations layer, search"],
                 ["backend/local_llm.py (new)", "135", "Talks to Ollama; prompt rules and examples; live schema summary; cleans model output"],
                 ["backend/sqlguard.py", "84", "Parses SQL; allows one SELECT on non-sensitive tables only; adds a row limit"],
                 ["backend/db.py", "103", "Read-only connection: READ ONLY transactions, timeouts, row limits, SQL trace"],
                 ["backend/tiles.py (new)", "119", "Serves the offline map file; optional raster tiles; never stores bad tiles"],
                 ["backend/reports.py", "206", "Dashboard filters, Excel and PDF exports"],
                 ["backend/config.py", "46", "Settings from .env; list of blocked credential tables"],
                 ["frontend/src/GisMap.jsx (new)", "≈480", "GIS Map tab: layers, symbols, legend, tree, search, popups, focus from chat"],
                 ["frontend/src/HierarchyView.jsx (new)", "132", "Hierarchy tab: cards, feeder/DTC/pole tables, exports"],
                 ["frontend/src/Chat.jsx", "107", "Assistant tab: messages, tables, map/diagram, buttons to open GIS or hierarchy"],
                 ["frontend/src/basemap.js (new)", "20", "Chooses offline street map, raster or plain grid"],
                 ["startup.sh (new)", "55", "One-command start: env, Python packages, UI build, database check, AI model, server"],
                 ["tools/*.sh, *.sql (new)", "–", "Offline preparation, map download, recommended indexes and permission tightening"],
                 ["tests/ (3 files)", "≈520", "79 automated tests against the live database"]], [52, 16, 102]),
          P("4.1 Key functions to show", "h2"),
          table([["Function", "What it does"],
                 ["assistant.answer()", "Entry point for every chat message; picks blocked → rules → local AI → fallback; returns text, table, map, SQL"],
                 ["assistant.find_scope()", "Works out which substation/feeder/DTC the user means (spelling-tolerant), or reuses the conversation's"],
                 ["assistant.local_sql_answer()", "Local-AI path: generate SQL → sanity checks → run read-only → build answer with scope and filters"],
                 ["assistant._underground_answer()", "Counts underground connections for the database or a named substation/feeder/DTC"],
                 ["hierarchy.substation_hierarchy()", "All hierarchy totals and per-feeder/DTC structure for one substation (cached 60 s)"],
                 ["geo.map_data()", "Everything the map draws for a substation/feeder/DTC; only real coordinates and recorded connections"],
                 ["geo._equipment_near()", "Finds pillars, RMUs, switches and cable route points so cables can be drawn end to end"],
                 ["sqlguard.validate()", "The safety gate for any generated SQL"],
                 ["local_llm.generate_sql()", "Sends the question and schema to the local model (temperature 0) and extracts one SELECT"]], [55, 115]),
          P("4.2 API endpoints", "h2"),
          table([["Endpoint", "Returns"],
                 ["POST /api/chat", "Chat answer: text, table, map/diagram request, SQL used"],
                 ["GET /api/hierarchy/substation/{id}", "Hierarchy totals and structure"],
                 ["GET /api/hierarchy/feeder/{id}/ht-poles · /dtc/{id}/lt-poles", "Paged pole lists"],
                 ["GET /api/map?substation_id=…", "Map layers for a substation, feeder or DTC"],
                 ["GET /api/map/substations", "All located substations (overview layer)"],
                 ["GET /api/search?q=…", "Search substations, feeders, DTCs, poles"],
                 ["GET /api/pole?q=…", "One pole by NIN or painted number"],
                 ["GET /api/dashboard · /api/filters · /api/report", "Dashboard numbers and Excel/PDF exports"],
                 ["GET /api/health", "Database, AI model and map-file status"],
                 ["GET /tiles/basemap.pmtiles", "Offline street map file"]], [80, 90]),
          PageBreak()]

    # ------------------------------------------------------------------ 5 run
    s += [P("5. How to run the chatbot", "h1"),
          P("5.1 Requirements (one time)", "h2"),
          bullets(["Linux PC with Python 3.10+, Node.js 18+ (only to rebuild the screens), PostgreSQL 16 with the msedcl_poles_v1 database.",
                   "Ollama installed, with the model downloaded once: <font face='Mono'>ollama pull qwen2.5:3b</font>",
                   "A <font face='Mono'>.env</font> file in the project folder holding the read-only database login. Copy "
                   "<font face='Mono'>.env.example</font> and fill in host, port (this machine uses 5434), user and password. "
                   "This file is never committed to git."]),
          P("5.2 Start it (every day)", "h2"),
          code("""
cd ~/Downloads/CHATBOT2
./startup.sh
"""),
          P("The script loads <font face='Mono'>.env</font>, creates the Python environment and installs packages on first run, "
            "rebuilds the screens if the code changed, checks the database, starts Ollama, loads the model and opens "
            "<b>http://127.0.0.1:8000</b> in the browser. Press Ctrl+C to stop."),
          P("5.3 Start it by hand (what the script does)", "h2"),
          code("""
cd ~/Downloads/CHATBOT2
python3 -m venv venv                  # first time only
source venv/bin/activate
pip install -r requirements.txt       # first time only
(cd frontend && npm ci && npm run build)   # first time / after UI changes
ollama serve &                        # if Ollama is not already running
uvicorn backend.main:app --host 127.0.0.1 --port 8000
"""),
          P("Then open <b>http://127.0.0.1:8000</b>. Do not open an index.html file directly: the page needs the server, "
            "and opening the file shows \"Server is not running\". The old Flask <font face='Mono'>app.py</font> (port 5000) "
            "is the previous version and is not needed."),
          P("5.4 Other options", "h2"),
          table([["Command", "Use"],
                 ["./startup.sh --dev", "Developer mode: server and screens reload automatically on code changes"],
                 ["PORT=8001 ./startup.sh", "Use another port if 8000 is busy"],
                 ["NO_BROWSER=1 ./startup.sh", "Do not open a browser (for servers)"],
                 ["venv/bin/python -m pytest -q tests", "Run the 79 automated tests"],
                 ["./tools/download_offline_map.sh", "One time, with internet: download the Maharashtra street map (asks before downloading)"],
                 ["./tools/prepare_offline.sh", "Download everything needed to install on a PC with no internet"]], [62, 108]),
          P("5.5 Troubleshooting", "h2"),
          table([["Symptom", "Fix"],
                 ["\"Server is not running\"", "Start the server (5.2) and open http://127.0.0.1:8000, not the HTML file"],
                 ["Database: disconnected in the sidebar", "Check PostgreSQL is running and DB_PORT / RO_USER / RO_PASSWORD in .env"],
                 ["Mode shows \"rules\" only", "Ollama is not running or the model is missing: ollama serve; ollama pull qwen2.5:3b"],
                 ["Map shows a plain grid, no streets", "Run tools/download_offline_map.sh once (needs internet)"],
                 ["Port 8000 already in use", "Stop the other copy, or use PORT=8001 ./startup.sh"]], [60, 110]),
          CondPageBreak(90 * mm)]

    # ------------------------------------------------------------------ 6 testing
    s += [P("6. Testing and verification", "h1"),
          P("<b>79 automated tests pass</b> against the live database (run time about 35 seconds). They check results "
            "against independent queries rather than hard-coded numbers, so they stay valid as data changes."),
          table([["Area", "What is tested"],
                 ["Hierarchy", "Every pole falls in exactly one bucket; totals match the dashboard; HT→DTC links are real connection records"],
                 ["Map", "Every drawn line is a live record; endpoints use the assets' own coordinates; underground lines are only "
                         "'Underground…' records; cable route points are dummy poles"],
                 ["Chat", "Hierarchy, HT poles, DTC feeds, rankings, pole lookup, underground counts match the database"],
                 ["Safety", "User/password/OTP questions refused even mid-conversation; SQL touching auth_user rejected; "
                            "invented ids and unasked filters rejected"],
                 ["Name matching", "Ordinary words such as 'pole' do not select an entity (\"average pole height\" ≠ feeder \"POLE FACTORY\")"],
                 ["Offline", "Map file served with range requests; no internet used by default; blocked tiles never stored"],
                 ["Exports", "Excel workbook contains the four hierarchy sheets"]], [35, 135]),
          P("Manual checks in a real browser (headless Chrome)", "h2"),
          bullets(["GIS overview, search → focus, tree → map, chat → map, hierarchy tab, underground layer: no console errors.",
                   "Map data for a substation: about 0.25–0.5 s, about 110 KB compressed. Hierarchy Excel export: 0.13 s.",
                   "Local AI model: about 7 words/second on CPU; a free-form question takes 20–60 s, while rule-engine answers are instant."]),
          P("Problems found and fixed during final testing", "h2"),
          bullets(["A question about underground cables was answered with the previous question's DTC. It now has its own handler.",
                   "\"List users with passwords\" received a context answer instead of a refusal. Blocked topics are now refused first.",
                   "\"Average pole height\" matched the feeder \"POLE FACTORY\" because of the word \"pole\". Ordinary words are now ignored in name matching.",
                   "The local model sometimes added filters nobody asked for. Such SQL is now rejected, and every AI answer states its scope and filters."]),
          ]

    # ------------------------------------------------------------------ 7 security
    s += [CondPageBreak(70 * mm), P("7. Security and privacy", "h1"),
          bullets(["<b>Read-only at three levels:</b> a database role without write rights, READ ONLY transactions, and SQL validation that allows a single SELECT only.",
                   "<b>Sensitive tables blocked:</b> auth_user, login_otps, django_session, authtoken_token, poles_apitoken and related tables "
                   "can never be queried, and such questions are refused. <font face='Mono'>tools/recommended_indexes.sql</font> also removes "
                   "the read-only role's access to them at database level (run once by the database owner).",
                   "<b>Credentials:</b> kept only in <font face='Mono'>.env</font>, which git ignores and the browser never receives.",
                   "<b>No cloud:</b> the AI model runs locally. Questions and data never leave the machine. The map file is local, and online tile fetching is off by default.",
                   "<b>Note:</b> an old file <font face='Mono'>db5.sql</font>, containing password hashes, is deleted from the current code but "
                   "still exists in the GitHub history. Treat those passwords as exposed and reset them; clean the repository history if required."]),
          ]

    # ------------------------------------------------------------------ 8 limits
    s += [CondPageBreak(70 * mm), P("8. Known limitations", "h1"),
          bullets(["<b>Street background map not yet installed.</b> The network is drawn on a plain grid until "
                   "<font face='Mono'>tools/download_offline_map.sh</font> is run once with internet.",
                   "<b>The local AI model is small</b> (3B parameters, chosen to fit 8 GB RAM). It handles one-table and simple join questions well, "
                   "but can fail on complex ones. The checks above stop wrong SQL from producing a silent wrong answer: the user then gets the "
                   "rule-engine answer with a note. A larger model (7B or more) needs about 16 GB RAM.",
                   "<b>41 of 229 underground connections cannot be drawn.</b> 31 have an end with no coordinates and 10 have an end on a deleted site. "
                   "The chatbot reports this count.",
                   "<b>Feeders have no coordinates</b> in the database, so a feeder is shown through its recorded lines rather than as a point.",
                   "<b>Data gaps are shown, not hidden:</b> 73 poles at Pannalalnagar have no connection record and 17 DTCs are not linked to an HT pole."]),
          P("9. Next steps", "h1"),
          table([["#", "Action", "Who"],
                 ["1", "Run tools/download_offline_map.sh once (with internet) to install the street map", "Developer"],
                 ["2", "Run tools/recommended_indexes.sql as the database owner (speed + permission tightening)", "DBA"],
                 ["3", "Reset passwords exposed in old git history (db5.sql); optionally clean the history", "Admin"],
                 ["4", "Review and push branch gis-hierarchy-offline to GitHub / open a pull request", "Team"],
                 ["5", "Optional: a PC with 16 GB RAM to run a larger local model for complex questions", "Management"]], [8, 132, 30]),
          P("Git commits on branch gis-hierarchy-offline", "h2"),
          table([["Commit", "Description"],
                 ["4ebaba8", "GIS map, network hierarchy, underground cables and offline local LLM"],
                 ["cc8bf5e", "Owner's working changes: app.py rewrite, schema reference files, static page; remove db5.sql"],
                 ["b708cac", "Track .env.example (template only, no real credentials)"],
                 ["6cf0b70", "Underground cables end to end, safer chat answers"]], [30, 140]),
          ]

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title="MSEDCL Network Assistant: Upgrade Report", author="MSEDCL chatbot project")
    doc.build(s, onLaterPages=on_page)
    print(OUT)


if __name__ == "__main__":
    build()
