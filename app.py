"""
Chat + map web app on top of nl2sql.py (keep both files in the same folder).

    export DATABASE_URL='postgresql://USER:PASSWORD@localhost:5432/DBNAME'
    python app.py            # then open http://127.0.0.1:5000
"""
import os
import re
import threading

from flask import Flask, request, jsonify
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from nl2sql import NL2SQL, SUGGESTIONS

LAT_NAMES = ("latitude", "lat", "gps_latitude", "geo_lat")
LNG_NAMES = ("longitude", "lng", "long", "lon", "gps_longitude", "geo_long")
MAX_POINTS = 2000


class MapNL2SQL(NL2SQL):
    """Remembers the FROM/WHERE of each query so the map shows the same records."""

    def __init__(self, engine):
        super().__init__(engine)
        self.last = None

    def _run(self, sql, params=None):
        flat = " ".join(sql.split())
        m = re.search(r" FROM (\w+) t\b(.*?)(?= GROUP BY | ORDER BY |$)", flat)
        if m:
            self.last = (m.group(1), m.group(2), dict(params or {}))
        return super()._run(sql, params)

    def coord_exprs(self, table, alias):
        """(lat_sql, lng_sql) for a table, or None if it has no coordinates."""
        cols = {c.lower(): c for c in self.columns(table)}
        lat = next((cols[n] for n in LAT_NAMES if n in cols), None)
        lng = next((cols[n] for n in LNG_NAMES if n in cols), None)
        if lat and lng:
            def num(c):
                v = f'{alias}."{c}"::text'
                return f"(CASE WHEN {v} ~ '^\\s*-?[0-9]+(\\.[0-9]+)?\\s*$' THEN {v}::float END)"
            return num(lat), num(lng)
        geo = super()._run(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = :t AND udt_name IN ('geometry','geography') LIMIT 1",
            {"t": table})
        if geo:
            g = f'ST_Centroid({alias}."{geo[0][0]}"::geometry)'
            return f"ST_Y({g})", f"ST_X({g})"
        return None

    def map_points(self):
        if not self.last:
            return [], "No map for this answer."
        table, rest, params = self.last
        pos = self.coord_exprs(table, "t")
        if not pos and "site_id" in self.columns(table):
            pos = self.coord_exprs("sites", "msite")
            if pos:
                join = " LEFT JOIN sites msite ON msite.id = t.site_id"
                head, sep, tail = rest.partition(" WHERE ")
                rest = head + join + sep + tail
        if not pos:
            return [], f"No location columns found for table '{table}'."
        name = next((c for c in ("name", "display_name", "dtc_name", "nin", "code")
                     if c in self.columns(table)), "id")
        sql = (f'SELECT {pos[0]} AS lat, {pos[1]} AS lng, t."{name}" '
               f"FROM {table} t{rest}")
        sql = f"SELECT * FROM ({sql}) p WHERE lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180 " \
              f"AND NOT (lat = 0 AND lng = 0) LIMIT {MAX_POINTS}"
        rows = super()._run(sql, params)
        points = [[float(r[0]), float(r[1]), str(r[2] or "(unnamed)")] for r in rows]
        if not points:
            return [], "The matching records have no coordinates saved."
        note = f"{len(points):,} locations on the map"
        if len(points) == MAX_POINTS:
            note += " (limit reached, narrow your question to see the rest)"
        return points, note


    def records(self, limit=100):
        """Rows behind the last answer, without ids, geometry or secrets."""
        if not self.last:
            return [], []
        table, rest, params = self.last
        hide = ("password", "token", "secret", "otp", "geom")
        cols = [c for c in self.columns(table)
                if c != "id" and not c.endswith("_id") and not any(h in c.lower() for h in hide)][:12]
        if not cols:
            return [], []
        sel = ", ".join(f't."{c}"' for c in cols)
        rows = super()._run(f"SELECT {sel} FROM {table} t{rest} LIMIT {limit}", params)
        return cols, [["" if v is None else str(v) for v in r] for r in rows]


app = Flask(__name__)
def _database_url():
    """DATABASE_URL if set, otherwise the read-only login from .env (same as run.sh uses)."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    from backend import config  # loads .env
    return URL.create("postgresql+psycopg2", username=config.RO_USER, password=config.RO_PASSWORD,
                      host=config.DB_HOST, port=int(config.DB_PORT), database=config.DB_NAME)


bot = MapNL2SQL(create_engine(_database_url(), pool_pre_ping=True,
                              connect_args={"options": "-c default_transaction_read_only=on"}))
lock = threading.Lock()


@app.post("/ask")
def ask():
    q = (request.get_json(silent=True) or {}).get("question", "").strip()
    if not q:
        return jsonify(text="Type a question first.", points=[])
    with lock:
        bot.last = None
        try:
            res = bot.answer(q)
        except Exception as e:
            app.logger.exception("query failed")
            return jsonify(text=f"The query failed: {type(e).__name__}. See the terminal for details.", points=[])
        if res is None:
            return jsonify(text=SUGGESTIONS, points=[])
        cols, rows, points, note = [], [], [], ""
        if res.get("sql"):
            try:
                cols, rows = bot.records()
            except Exception:
                app.logger.exception("records query failed")
            try:
                points, note = bot.map_points()
            except Exception:
                app.logger.exception("map query failed")
                note = "Map could not load. See the terminal for details."
    return jsonify(text=res["text"], sql=res.get("sql"), columns=cols, rows=rows, points=points, note=note)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MSEDCL asset assistant</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
*{box-sizing:border-box}
body{margin:0;height:100vh;display:flex;flex-direction:column;font:15px/1.5 system-ui,sans-serif;background:#eef2f5;color:#14222e}
header{display:flex;justify-content:space-between;align-items:center;padding:12px 20px;background:#0f3452;color:#fff;border-bottom:4px solid #f2b705}
header h1{margin:0;font-size:19px}
main{flex:1;display:flex;min-height:0}
#side{width:460px;display:flex;flex-direction:column;background:#fff;border-right:1px solid #cfd8df}
#log{flex:1;overflow:auto;padding:16px}
.msg{padding:12px 14px;border-radius:10px;margin-bottom:12px;background:#f0f4f7;white-space:pre-wrap;overflow-wrap:anywhere}
.me{background:#0f3452;color:#fff;margin-left:70px}
.row{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:6px 0;border-bottom:1px solid #d8e0e6}
.bar{grid-column:1/-1;height:5px;background:#f2b705;border-radius:3px}
small,details{display:block;margin-top:8px;color:#526474;white-space:normal}
#chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 16px}
button{border:0;border-radius:8px;background:#f2b705;color:#14222e;padding:10px 18px;font:inherit;font-weight:600;cursor:pointer}
#chips button,header button{font-size:13px;font-weight:400;padding:5px 10px;background:#e3eaf0}
form{display:flex;gap:8px;padding:12px 16px}
input{flex:1;min-width:0;padding:11px;border:1px solid #93a4b3;border-radius:8px;font:inherit}
#right{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#map{height:60%;display:none}
#data{flex:1;overflow:auto;padding:16px;min-width:0}
table{border-collapse:collapse;background:#fff;width:100%;font-size:13px}
th,td{border:1px solid #d8e0e6;padding:6px 10px;text-align:left;white-space:nowrap}
th{position:sticky;top:-16px;background:#0f3452;color:#fff}
@media(max-width:800px){main{flex-direction:column}#side{width:100%;height:60%}}
</style></head><body>
<header><h1>MSEDCL asset assistant</h1><button id="clear">Clear chat</button></header>
<main><div id="side"><div id="log"></div><div id="chips"></div>
<form id="f"><input id="q" placeholder="Ask about poles, substations, feeders..." autocomplete="off"><button>Ask</button></form></div>
<div id="right"><div id="map"></div><div id="data">Matching records appear here.</div></div></main>
<script>
const $ = id => document.getElementById(id), log = $('log');
const esc = s => String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const bold = s => esc(s).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>');
let map, layer;
function draw(points){
  $('map').style.display = points.length ? 'block' : 'none';
  if(!points.length) return;
  if(!map){
    map=L.map('map',{preferCanvas:true});
    const street=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
    const satellite=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{attribution:'Imagery &copy; Esri'});
    L.control.layers({'Street':street,'Satellite':satellite}).addTo(map);
    L.control.scale({imperial:false}).addTo(map);
    layer=L.featureGroup().addTo(map);
  }
  map.invalidateSize(); layer.clearLayers();
  points.forEach(p=>L.circleMarker([p[0],p[1]],{radius:5,color:'#0f3452',fillColor:'#f2b705',fillOpacity:.9,weight:1}).bindPopup(esc(p[2])).addTo(layer));
  map.fitBounds(layer.getBounds(),{maxZoom:16,padding:[20,20]});
}
function add(html,cls){const d=document.createElement('div');d.className='msg '+(cls||'');d.innerHTML=html;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
function format(text){
  const lines = text.split('\n').filter(l=>l.trim());
  const pick = l => l.match(/^• \*\*(.+?):\*\* ([\d,.]+)$/);
  const max = Math.max(1,...lines.map(pick).filter(Boolean).map(m=>+m[2].replace(/,/g,'')));
  return lines.map(l=>{const m=pick(l);
    return m ? `<div class="row"><span>${esc(m[1])}</span><b>${m[2]}</b><div class="bar" style="width:${100*m[2].replace(/,/g,'')/max}%"></div></div>`
             : `<div>${bold(l)}</div>`}).join('');
}
async function ask(q){
  add(esc(q),'me'); const box=add('Searching...');
  try{
    const r=await (await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})})).json();
    box.style.whiteSpace='normal';
    box.innerHTML=format(r.text)+(r.sql?'<details><summary>Show SQL</summary>'+esc(r.sql)+'</details>':'');
    draw(r.points||[]);
    if(r.note) box.innerHTML+='<small>'+esc(r.note)+'</small>';
    const rows=r.rows||[];
    $('data').innerHTML=rows.length ? `<p>Showing ${rows.length} matching records (up to 100)</p><table><tr>${r.columns.map(c=>'<th>'+esc(c.replace(/_/g,' '))+'</th>').join('')}</tr>${rows.map(x=>'<tr>'+x.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</table>` : 'No records to list for this answer.';
  }catch(e){box.textContent='Could not reach the server. Check that app.py is still running.'}
  log.scrollTop=log.scrollHeight;
}
['How many poles are there?','Show substations by circle','Which circle has the most poles?','Pole types distribution','List feeders'].forEach(t=>{
  const b=document.createElement('button');b.textContent=t;b.onclick=()=>ask(t);$('chips').appendChild(b)});
$('f').onsubmit=e=>{e.preventDefault();const q=$('q').value.trim();if(q){$('q').value='';ask(q)}};
const hello=()=>add('Type a question or pick one below. Matching records appear beside the chat.');
$('clear').onclick=()=>{log.innerHTML='';$('data').textContent='Matching records appear here.';draw([]);hello()};
hello();
</script></body></html>"""


@app.get("/")
def home():
    return PAGE


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
