import csv
import json
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "replay" / "GEXexportLiveReal"
OUTPUT = ROOT / "GEX_Live_Performance_Dashboard.html"
DATE_FOLDER = re.compile(r"^\d{8}$")
NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def number(value):
    value = (value or "").strip()
    return float(value) if NUMBER.fullmatch(value) else None


def load_records():
    groups = defaultdict(list)
    raw_count = 0
    snapshots = []

    for folder in sorted(path for path in SOURCE.iterdir() if path.is_dir() and DATE_FOLDER.fullmatch(path.name)):
        snapshots.append(folder.name)
        for path in sorted(folder.glob("*_trades*.csv")):
            if path.name.endswith("_trades_diamond.csv"):
                variant = path.stem.removesuffix("_trades_diamond")
                entry_type = "diamond"
            elif path.name.endswith("_trades.csv"):
                variant = path.stem.removesuffix("_trades")
                entry_type = "primary"
            else:
                continue
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                for row_index, row in enumerate(csv.DictReader(stream)):
                    raw_count += 1
                    symbol = (row.get("symbol") or "").strip()
                    signal_time = (row.get("signal_time") or "").strip()
                    direction = (row.get("dir") or "").strip().upper()
                    key = (variant, entry_type, symbol, signal_time, direction)
                    groups[key].append({"variant": variant, "entry_type": entry_type, "symbol": symbol, "snapshot": folder.name,
                                        "row_index": row_index, "row": row})

    records = []
    intra_snapshot_duplicates = 0
    conflicting_outcomes = 0
    for key, copies in groups.items():
        by_snapshot = defaultdict(list)
        for copy in copies:
            by_snapshot[copy["snapshot"]].append(copy)
        intra_snapshot_duplicates += sum(max(0, len(items) - 1) for items in by_snapshot.values())

        completed = [copy for copy in copies if number(copy["row"].get("result_pts")) is not None]
        outcomes = {(number(copy["row"].get("result_pts")), number(copy["row"].get("result_usd"))) for copy in completed}
        if len(outcomes) > 1:
            conflicting_outcomes += 1

        pool = completed or copies
        chosen = max(pool, key=lambda copy: (copy["snapshot"], copy["row"].get("exit_time") or "", copy["row_index"]))
        row = chosen["row"]
        points = number(row.get("result_pts"))
        records.append({
            "variant": chosen["variant"],
            "entryType": chosen["entry_type"],
            "symbol": chosen["symbol"],
            "state": (row.get("state") or "").strip().lower(),
            "signalTime": (row.get("signal_time") or "").strip(),
            "triggerTime": (row.get("trigger_time") or "").strip(),
            "exitTime": (row.get("exit_time") or "").strip(),
            "direction": (row.get("dir") or "").strip().upper(),
            "level": (row.get("level") or "Unspecified").strip(),
            "score": number(row.get("score")),
            "entry": number(row.get("entry")),
            "exit": number(row.get("exit")),
            "points": points,
            "usd": number(row.get("result_usd")),
            "qty": number(row.get("qty")),
            "reason": (row.get("reason") or "").strip(),
            "target": (row.get("target_name") or "").strip(),
            "snapshot": chosen["snapshot"],
            "conflict": len(outcomes) > 1,
        })

    records.sort(key=lambda item: (item["exitTime"] or item["signalTime"], item["variant"], item["symbol"]))
    closed = [item for item in records if item["points"] is not None]
    live_closed = [item for item in closed if item["state"] == "live"]
    if not records:
        raise SystemExit(f"No *_trades.csv exports found under {SOURCE}")

    meta = {
        "source": "replay/GEXexportLiveReal",
        "snapshotCount": len(snapshots),
        "firstSnapshot": snapshots[0] if snapshots else "",
        "lastSnapshot": snapshots[-1] if snapshots else "",
        "rawRows": raw_count,
        "uniqueSignals": len(records),
        "duplicatesCollapsed": raw_count - len(records),
        "intraSnapshotDuplicates": intra_snapshot_duplicates,
        "conflictingOutcomeKeys": conflicting_outcomes,
        "closedAll": len(closed),
        "closedLive": len(live_closed),
        "missingUsdRows": sum(item["usd"] is None for item in closed),
        "variants": sorted({item["variant"] for item in records}),
        "entryTypes": sorted({item["entryType"] for item in records}),
        "records": records,
    }
    return meta


def print_performance_summary(records, population, entry_type, title):
    rows = [item for item in records if item["points"] is not None and item["entryType"] == entry_type
            and (population == "all" or item["state"] == "live")]
    total_usd = sum(item["usd"] or 0 for item in rows)
    wins = sum((item["usd"] if item["usd"] is not None else item["points"]) > 0 for item in rows)
    print(f"\n{title}: {len(rows)} completed, net ${total_usd:,.0f}, win rate {100 * wins / len(rows):.1f}%" if rows else f"\n{title}: no completed outcomes")
    for variant in sorted({item["variant"] for item in rows}):
        subset = [item for item in rows if item["variant"] == variant]
        net = sum(item["usd"] or 0 for item in subset)
        wins = sum((item["usd"] if item["usd"] is not None else item["points"]) > 0 for item in subset)
        print(f"  {variant}: n={len(subset)}, net=${net:,.0f}, avg=${net / len(subset):,.2f}, win={100 * wins / len(subset):.1f}%")
        levels = defaultdict(list)
        for item in subset:
            levels[item["level"]].append(item)
        candidates = [(sum(row["usd"] or 0 for row in values) / len(values), level, values)
                      for level, values in levels.items() if len(values) >= 5]
        if candidates:
            avg, level, values = max(candidates)
            print(f"    best level (n>=5): {level}, n={len(values)}, avg=${avg:,.2f}/trade")


HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GEX Live Export Performance</title>
<style>
:root{color-scheme:light;--paper:#f4f6f2;--white:#fff;--ink:#17231f;--muted:#65716c;--line:#dce3dd;--green:#17735d;--red:#c8513b;--blue:#4778a8;--gold:#bd8125;--mint:#e1f1eb;--rose:#f8e8e3;--shadow:0 10px 24px #17231f0b}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.45 "Bahnschrift","Aptos",sans-serif}header{background:#183c34;color:#f5f7f3;padding:30px max(24px,calc((100vw - 1200px)/2)) 26px;border-bottom:5px solid #d5a548}.eyebrow{font:700 11px/1.2 "Consolas",monospace;letter-spacing:1.2px;text-transform:uppercase;color:#b9d8ca}h1{font:600 34px/1.1 "Georgia",serif;margin:9px 0 8px;letter-spacing:0}.lede{margin:0;color:#d4e2db;max-width:760px}.top-meta{margin-top:16px;font:12px "Consolas",monospace;color:#b9d8ca}
main{max-width:1200px;margin:0 auto;padding:20px 24px 56px}.toolbar{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:5px 0 17px;border-bottom:1px solid var(--line)}.control-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.control-label{font-size:12px;color:var(--muted)}.segmented{display:inline-flex;border:1px solid #bdc9c1;background:#e8ede8;padding:3px;border-radius:6px;gap:3px}.segmented button,.select-wrap select{font:600 13px "Bahnschrift","Aptos",sans-serif;color:var(--ink);border:0;border-radius:4px;padding:9px 13px;background:transparent;cursor:pointer}.segmented button.active{background:var(--white);box-shadow:0 1px 5px #17231f1a}.select-wrap{display:flex;align-items:center;gap:9px;color:var(--muted);font-size:13px}.select-wrap select{border:1px solid var(--line);background:var(--white);min-width:190px}
.notice{margin:16px 0 18px;padding:12px 15px;border-left:4px solid var(--gold);background:#fffaf0;color:#51452d;font-size:13px}.notice strong{color:#302918}.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);margin:18px 0 22px}.kpi{background:var(--white);padding:16px 18px;min-height:100px}.kpi-label{font:700 10px "Consolas",monospace;letter-spacing:.7px;text-transform:uppercase;color:var(--muted)}.kpi-value{font:600 28px/1.2 "Georgia",serif;margin-top:8px}.kpi-note{font-size:12px;color:var(--muted);margin-top:3px}.positive{color:var(--green)}.negative{color:var(--red)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:18px 0 26px}.panel{background:var(--white);border:1px solid var(--line);box-shadow:var(--shadow);padding:17px 18px;min-width:0}.panel h2,.section-title{font:600 21px/1.2 "Georgia",serif;margin:0 0 5px;letter-spacing:0}.sub{color:var(--muted);font-size:12px;margin:0 0 15px}.chart{width:100%;height:auto;display:block;overflow:visible}.chart text{font-family:"Consolas",monospace;font-size:11px;fill:var(--muted)}.chart .axis{stroke:var(--line);stroke-width:1}.chart .line{fill:none;stroke:var(--blue);stroke-width:3}.chart .point{fill:var(--blue);stroke:white;stroke-width:2}.chart .gridline{stroke:#e9eeea;stroke-width:1}.chart .bar-pos{fill:var(--green)}.chart .bar-neg{fill:var(--red)}.empty{padding:42px 10px;text-align:center;color:var(--muted);font-size:13px}.section{margin:25px 0 32px}.section-head{display:flex;justify-content:space-between;align-items:end;gap:12px;margin-bottom:12px}.section-head .sub{margin:0}.tables{display:grid;grid-template-columns:1.2fr .8fr;gap:18px}.table-wrap{overflow:auto;background:var(--white);border:1px solid var(--line);box-shadow:var(--shadow)}table{border-collapse:collapse;width:100%;font-size:12px;white-space:nowrap}th{text-align:left;background:#eaf0eb;color:#45534c;font:700 10px "Consolas",monospace;letter-spacing:.4px;text-transform:uppercase;padding:10px 11px;position:sticky;top:0}td{padding:9px 11px;border-top:1px solid #edf0ed}tbody tr:hover{background:#f7faf7}.num{text-align:right;font-variant-numeric:tabular-nums}.tag{display:inline-block;padding:3px 7px;border-radius:3px;background:#edf2ee;color:#4b5a53;font:11px "Consolas",monospace}.small-note{font-size:12px;color:var(--muted);margin-top:9px}.table-tools{display:flex;gap:10px;align-items:center;justify-content:space-between;margin:9px 0 10px}.table-tools input{border:1px solid var(--line);background:var(--white);padding:9px 11px;min-width:220px;border-radius:4px;font:13px "Bahnschrift","Aptos",sans-serif}.footer{border-top:1px solid var(--line);padding-top:14px;margin-top:32px;color:var(--muted);font-size:12px}.source-note{font:11px "Consolas",monospace;color:var(--muted)}
@media(max-width:850px){.grid,.tables{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:520px){header{padding:24px 18px 20px}h1{font-size:29px}main{padding:14px 14px 40px}.kpis{grid-template-columns:1fr 1fr}.kpi{padding:13px}.kpi-value{font-size:23px}.panel{padding:14px}.section-head{align-items:start;flex-direction:column}.table-tools input{min-width:0;width:100%}.select-wrap{width:100%;justify-content:space-between}.select-wrap select{flex:1}}
</style>
</head>
<body>
<header>
  <div class="eyebrow">Flowhunter / Signal Export Review</div>
  <h1>GEX Live Performance</h1>
  <p class="lede">A consolidated view of the instrument and bar-type exports, with repeated dated snapshots deduplicated to individual signal records.</p>
  <div class="top-meta" id="metaLine"></div>
</header>
<main>
  <div class="toolbar">
    <div class="control-row">
      <span class="control-label">Entry model</span>
      <div class="segmented" role="group" aria-label="Entry model">
        <button id="primaryButton" class="active" type="button">Primary trigger</button>
        <button id="diamondButton" type="button">Diamond close</button>
      </div>
    </div>
    <div class="control-row">
      <span class="control-label">Signal population</span>
      <div class="segmented" role="group" aria-label="Outcome population">
        <button id="liveButton" class="active" type="button">Live signals</button>
        <button id="allButton" type="button">All outcomes</button>
      </div>
    </div>
    <label class="select-wrap">Instrument / indicator
      <select id="variantSelect"><option value="all">All exports</option></select>
    </label>
  </div>
  <div class="notice"><strong>Read this as indicator-tracked performance, not broker P&amp;L.</strong> “Live” means the signal was generated while the indicator was running in real time. The primary model enters at the trigger; diamond is an alternative twin entered at the signal-bar close. These alternatives are shown separately, not added together. Exits are indicator-tracked and not broker-verified. Logged dollars include quantity and point value, but not commissions, spread, or slippage. “All outcomes” includes historical warm-up signals.</div>
  <section class="kpis" id="kpis" aria-label="Performance summary"></section>
  <div class="grid">
    <section class="panel"><h2>Net logged P&amp;L by export</h2><p class="sub">USD sum for completed outcomes at the logged quantity.</p><div id="variantChart"></div></section>
    <section class="panel"><h2>Combined cumulative P&amp;L</h2><p class="sub">All selected exports combined by exit date. Not normalized for account size or margin.</p><div id="equityChart"></div></section>
  </div>
  <section class="section">
    <div class="section-head"><div><h2 class="section-title">Performance by indicator export</h2><p class="sub">One row per instrument and configured bar type.</p></div></div>
    <div class="table-wrap"><table><thead><tr><th>Export</th><th class="num">Closed</th><th class="num">W / L</th><th class="num">Win %</th><th class="num">Net USD</th><th class="num">Avg / trade</th><th class="num">Net points</th><th class="num">Profit factor</th></tr></thead><tbody id="variantTable"></tbody></table></div>
  </section>
  <section class="section">
    <div class="section-head"><div><h2 class="section-title">Best observed GEX level by export</h2><p class="sub">Ranks levels by average logged USD per completed trade; minimum sample of 5.</p></div></div>
    <div class="table-wrap"><table><thead><tr><th>Export</th><th>Level</th><th class="num">Trades</th><th class="num">Win %</th><th class="num">Net USD</th><th class="num">Avg / trade</th></tr></thead><tbody id="levelTable"></tbody></table></div>
    <p class="small-note">These are exploratory splits, not validated signals. Small samples and repeated strategy variants can make a level look unusually strong; compare expectancy and trade count together.</p>
  </section>
  <div class="tables">
    <section class="panel"><h2>Score-band outcomes</h2><p class="sub">Completed outcomes grouped by the indicator’s recorded score.</p><div class="table-wrap"><table><thead><tr><th>Score</th><th class="num">Trades</th><th class="num">Win %</th><th class="num">Net USD</th><th class="num">Avg / trade</th></tr></thead><tbody id="scoreTable"></tbody></table></div></section>
    <section class="panel"><h2>Directional outcomes</h2><p class="sub">Combined across the selected export filter.</p><div class="table-wrap"><table><thead><tr><th>Direction</th><th class="num">Trades</th><th class="num">Win %</th><th class="num">Net USD</th><th class="num">Avg / trade</th></tr></thead><tbody id="directionTable"></tbody></table></div></section>
  </div>
  <section class="section">
    <div class="section-head"><div><h2 class="section-title">Completed signal outcomes</h2><p class="sub" id="tradeTableSub"></p></div></div>
    <div class="table-tools"><input id="tradeSearch" type="search" placeholder="Filter by level, reason, direction…" aria-label="Filter completed outcomes"></div>
    <div class="table-wrap"><table><thead><tr><th>Exit time</th><th>Export</th><th>State</th><th>Direction</th><th>GEX level</th><th class="num">Score</th><th class="num">Qty</th><th class="num">Points</th><th class="num">Logged USD</th><th>Exit reason</th></tr></thead><tbody id="tradeTable"></tbody></table></div>
  </section>
  <div class="footer"><div id="qualityNote"></div><p class="source-note">Source: replay/GEXexportLiveReal dated snapshots. Duplicate identity: export variant + symbol + signal timestamp + direction. For repeated records, the latest snapshot containing a completed outcome is selected.</p></div>
</main>
<script id="dataset" type="application/json">__DATA__</script>
<script>
const DATA=JSON.parse(document.getElementById('dataset').textContent);
const $=id=>document.getElementById(id);
let mode='live',entryType='primary',variant='all',search='';
const variants=DATA.variants;
const labels={ngs_ES_2Minute:'ES / 2 Minute',ngs_ES_5Minute:'ES / 5 Minute',ngs_NQ_5Minute:'NQ / 5 Minute',ngs_YM_1Volumetric:'YM / Volumetric',ngs_YM_50678910:'YM / 50678910'};
const label=v=>labels[v]||v.replace(/^ngs_/,'').replaceAll('_',' / ');
const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(n||0);
const precise=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2}).format(n||0);
const pct=n=>`${(n||0).toFixed(1)}%`;
const signedClass=n=>n>0?'positive':n<0?'negative':'';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const selected=()=>DATA.records.filter(r=>r.points!==null&&r.entryType===entryType&&(mode==='all'||r.state==='live')&&(variant==='all'||r.variant===variant));
const sum=(rows,key)=>rows.reduce((a,r)=>a+(Number.isFinite(r[key])?r[key]:0),0);
function metrics(rows){const wins=rows.filter(r=>(r.usd??r.points)>0).length,losses=rows.filter(r=>(r.usd??r.points)<0).length;const gp=sum(rows.filter(r=>(r.usd??r.points)>0),'usd'),gl=Math.abs(sum(rows.filter(r=>(r.usd??r.points)<0),'usd'));return{n:rows.length,wins,losses,winRate:rows.length?wins*100/rows.length:0,net:sum(rows,'usd'),avg:rows.length?sum(rows,'usd')/rows.length:0,points:sum(rows,'points'),pf:gl?gp/gl:(gp?Infinity:0)}}
function detailedMetrics(rows){const ordered=rows.slice().sort((a,b)=>(a.exitTime||a.signalTime).localeCompare(b.exitTime||b.signalTime)||a.variant.localeCompare(b.variant));let currentWin=0,currentLoss=0,maxWins=0,maxLosses=0;for(const row of ordered){const value=row.usd??row.points;if(value>0){currentWin++;currentLoss=0;maxWins=Math.max(maxWins,currentWin)}else if(value<0){currentLoss++;currentWin=0;maxLosses=Math.max(maxLosses,currentLoss)}else{currentWin=0;currentLoss=0}}const byDay=new Map();let totalMinutes=0,durationCount=0;for(const row of rows){const exitDate=(row.exitTime||'').slice(0,10);if(exitDate)byDay.set(exitDate,(byDay.get(exitDate)||0)+1);const entry=row.entryType==='diamond'?row.signalTime:row.triggerTime;if(entry&&row.exitTime){const start=new Date(entry.replace(' ','T')),end=new Date(row.exitTime.replace(' ','T'));const minutes=(end-start)/60000;if(Number.isFinite(minutes)&&minutes>=0){totalMinutes+=minutes;durationCount++}}}const dollars=rows.map(r=>r.usd).filter(Number.isFinite);return{maxWins,maxLosses,largestWin:dollars.length?Math.max(0,...dollars):null,largestLoss:dollars.length?Math.min(0,...dollars):null,avgTradesPerDay:byDay.size?rows.length/byDay.size:null,activeDays:byDay.size,avgMinutes:durationCount?totalMinutes/durationCount:null,durationCount}}
function durationLabel(minutes){if(minutes===null)return'n/a';const rounded=Math.round(minutes);if(rounded<60)return`${rounded} min`;const hours=Math.floor(rounded/60),remaining=rounded%60;return remaining?`${hours}h ${remaining}m`:`${hours}h`}
function groupBy(rows,keyFn){const groups=new Map();for(const r of rows){const k=keyFn(r);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r)}return groups}
function renderKpis(rows,byVariant){const m=metrics(rows),d=detailedMetrics(rows);const eligible=byVariant.filter(x=>x.rows.length>=10).sort((a,b)=>b.stats.avg-a.stats.avg);const best=eligible[0];const cards=[['Closed outcomes',m.n.toLocaleString(),`${mode==='live'?'Live-signal rows':'Historical + live rows'}`],['Combined logged P&L',money(m.net),`${rows.length.toLocaleString()} completed outcomes`],['Win rate',pct(m.winRate),`${m.wins} wins / ${m.losses} losses`],['Highest expectancy',best?money(best.stats.avg):'n/a',best?`${label(best.variant)} · ${best.stats.n} outcomes`:'No export has 10 outcomes'],['Max win streak',d.maxWins,`consecutive completed trades`],['Max loss streak',d.maxLosses,`consecutive completed trades`],['Largest winner',d.largestWin===null?'n/a':money(d.largestWin),`logged USD · single trade`],['Largest loser',d.largestLoss===null?'n/a':money(d.largestLoss),`logged USD · single trade`],['Trades per active day',d.avgTradesPerDay===null?'n/a':d.avgTradesPerDay.toFixed(1),`${d.activeDays} days with exits`],['Avg time in market',durationLabel(d.avgMinutes),`${d.durationCount} trades with entry and exit times`]];$('kpis').innerHTML=cards.map((c,i)=>`<div class="kpi"><div class="kpi-label">${c[0]}</div><div class="kpi-value ${i===1?signedClass(m.net):i===3&&best?signedClass(best.stats.avg):i===6?signedClass(d.largestWin):i===7?signedClass(d.largestLoss):''}">${c[1]}</div><div class="kpi-note">${c[2]}</div></div>`).join('')}
function drawBars(items){const el=$('variantChart');if(!items.length){el.innerHTML='<div class="empty">No completed outcomes in this filter.</div>';return}const compact=el.clientWidth<520,W=compact?360:760,rowH=42,H=items.length*rowH+30,zero=compact?150:385,max=Math.max(1,...items.map(x=>Math.abs(x.net))),span=compact?138:315;let s=`<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Net logged P and L by indicator export">`;s+=`<line class="axis" x1="${zero}" y1="4" x2="${zero}" y2="${H-8}"/>`;items.forEach((x,i)=>{const y=9+i*rowH,len=Math.abs(x.net)/max*span,barX=x.net>=0?zero:zero-len,color=x.net>=0?'bar-pos':'bar-neg',tx=x.net>=0?barX+len+7:barX-7;s+=`<text x="8" y="${y+19}">${esc(label(x.variant))}</text><rect class="${color}" x="${barX}" y="${y+7}" width="${Math.max(1,len)}" height="20" rx="2"/><text x="${tx}" y="${y+21}" text-anchor="${x.net>=0?'start':'end'}" fill="${x.net>=0?'#17735d':'#c8513b'}">${esc(money(x.net))}</text>`});s+='</svg>';el.innerHTML=s}
function drawEquity(rows){const el=$('equityChart'),daily=new Map();for(const r of rows){const d=(r.exitTime||r.signalTime).slice(0,10);daily.set(d,(daily.get(d)||0)+(r.usd||0))}const dates=[...daily.keys()].sort();if(!dates.length){el.innerHTML='<div class="empty">No dated outcomes in this filter.</div>';return}let running=0;const points=dates.map(d=>({d,v:(running+=daily.get(d))}));const compact=el.clientWidth<520,W=compact?360:760,H=230,L=compact?64:54,R=compact?8:18,T=14,B=35,min=Math.min(0,...points.map(p=>p.v)),max=Math.max(0,...points.map(p=>p.v));const range=max-min||1;const x=i=>L+(dates.length<2?(W-L-R)/2:i*(W-L-R)/(dates.length-1));const y=v=>T+(max-v)*(H-T-B)/range;let s=`<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Combined cumulative logged P and L by exit date">`;for(let j=0;j<=4;j++){const v=min+(range*j/4),yy=y(v);s+=`<line class="gridline" x1="${L}" y1="${yy}" x2="${W-R}" y2="${yy}"/><text x="${L-8}" y="${yy+4}" text-anchor="end">${money(v)}</text>`}s+=`<polyline class="line" points="${points.map((p,i)=>`${x(i)},${y(p.v)}`).join(' ')}"/>`;points.forEach((p,i)=>{if(points.length<18||i%Math.ceil(points.length/12)===0||i===points.length-1)s+=`<circle class="point" cx="${x(i)}" cy="${y(p.v)}" r="4"><title>${p.d}: ${money(p.v)}</title></circle>`});const ticks=[...new Set([0,Math.floor((dates.length-1)/2),dates.length-1])];ticks.forEach(i=>{if(i>=0)s+=`<text x="${x(i)}" y="${H-9}" text-anchor="middle">${dates[i].slice(5)}</text>`});s+='</svg>';el.innerHTML=s}
function renderTables(rows){const byVariant=variants.map(v=>{const list=rows.filter(r=>r.variant===v),stats=metrics(list);return{variant:v,rows:list,stats}});$('variantTable').innerHTML=byVariant.map(x=>{const m=x.stats;return `<tr><td><span class="tag">${esc(label(x.variant))}</span></td><td class="num">${m.n}</td><td class="num">${m.wins} / ${m.losses}</td><td class="num">${pct(m.winRate)}</td><td class="num ${signedClass(m.net)}">${money(m.net)}</td><td class="num ${signedClass(m.avg)}">${precise(m.avg)}</td><td class="num">${m.points.toFixed(2)}</td><td class="num">${Number.isFinite(m.pf)?m.pf.toFixed(2):'∞'}</td></tr>`}).join('');
  const levelGroups=groupBy(rows,r=>`${r.variant}|||${r.level}`),levelRows=[];for(const [key,list] of levelGroups){if(list.length<5)continue;const [v,level]=key.split('|||');levelRows.push({v,level,list,m:metrics(list)})}const bestByVariant=variants.map(v=>levelRows.filter(x=>x.v===v).sort((a,b)=>b.m.avg-a.m.avg)[0]).filter(Boolean);$('levelTable').innerHTML=bestByVariant.length?bestByVariant.map(x=>`<tr><td><span class="tag">${esc(label(x.v))}</span></td><td>${esc(x.level)}</td><td class="num">${x.m.n}</td><td class="num">${pct(x.m.winRate)}</td><td class="num ${signedClass(x.m.net)}">${money(x.m.net)}</td><td class="num ${signedClass(x.m.avg)}">${precise(x.m.avg)}</td></tr>`).join(''):`<tr><td colspan="6">No level meets the five-outcome minimum in this filter.</td></tr>`;
  const scoreGroups=groupBy(rows,r=>r.score===null?'Not scored':r.score<50?'<50':r.score<60?'50–59':r.score<70?'60–69':'70+');const order=['<50','50–59','60–69','70+','Not scored'];$('scoreTable').innerHTML=order.filter(k=>scoreGroups.has(k)).map(k=>{const m=metrics(scoreGroups.get(k));return `<tr><td>${esc(k)}</td><td class="num">${m.n}</td><td class="num">${pct(m.winRate)}</td><td class="num ${signedClass(m.net)}">${money(m.net)}</td><td class="num ${signedClass(m.avg)}">${precise(m.avg)}</td></tr>`}).join('')||'<tr><td colspan="5">No data.</td></tr>';
  const dirs=groupBy(rows,r=>r.direction||'Unspecified');$('directionTable').innerHTML=[...dirs.entries()].map(([k,list])=>({k,m:metrics(list)})).sort((a,b)=>b.m.avg-a.m.avg).map(x=>`<tr><td>${esc(x.k)}</td><td class="num">${x.m.n}</td><td class="num">${pct(x.m.winRate)}</td><td class="num ${signedClass(x.m.net)}">${money(x.m.net)}</td><td class="num ${signedClass(x.m.avg)}">${precise(x.m.avg)}</td></tr>`).join('')||'<tr><td colspan="5">No data.</td></tr>';
  return byVariant}
function renderTrades(rows){const filtered=rows.filter(r=>!search||`${r.variant} ${r.level} ${r.reason} ${r.direction}`.toLowerCase().includes(search));const shown=filtered.slice().sort((a,b)=>(b.exitTime||b.signalTime).localeCompare(a.exitTime||a.signalTime)).slice(0,250);$('tradeTableSub').textContent=`Showing ${shown.length} of ${filtered.length} completed outcomes (maximum 250 displayed).`;$('tradeTable').innerHTML=shown.map(r=>`<tr><td>${esc(r.exitTime||r.signalTime)}</td><td>${esc(label(r.variant))}</td><td>${esc(r.state)}</td><td>${esc(r.direction)}</td><td>${esc(r.level)}</td><td class="num">${r.score??'—'}</td><td class="num">${r.qty??'—'}</td><td class="num ${signedClass(r.points)}">${r.points===null?'—':r.points.toFixed(2)}</td><td class="num ${signedClass(r.usd)}">${r.usd===null?'—':money(r.usd)}</td><td>${esc(r.reason)}</td></tr>`).join('')||'<tr><td colspan="10">No outcomes match this filter.</td></tr>'}
function render(){const rows=selected();const byVariant=variants.map(v=>({variant:v,rows:rows.filter(r=>r.variant===v)})).map(x=>({...x,net:sum(x.rows,'usd'),stats:metrics(x.rows)}));renderKpis(rows,byVariant);drawBars(byVariant.slice().sort((a,b)=>a.net-b.net));drawEquity(rows);renderTables(rows);renderTrades(rows)}
variants.forEach(v=>{const o=document.createElement('option');o.value=v;o.textContent=label(v);$('variantSelect').append(o)});
$('metaLine').textContent=`${DATA.snapshotCount} snapshots · ${DATA.firstSnapshot}—${DATA.lastSnapshot} · ${DATA.rawRows.toLocaleString()} rows reviewed`;
  $('liveButton').addEventListener('click',()=>{mode='live';$('liveButton').classList.add('active');$('allButton').classList.remove('active');render()});$('allButton').addEventListener('click',()=>{mode='all';$('allButton').classList.add('active');$('liveButton').classList.remove('active');render()});$('primaryButton').addEventListener('click',()=>{entryType='primary';$('primaryButton').classList.add('active');$('diamondButton').classList.remove('active');render()});$('diamondButton').addEventListener('click',()=>{entryType='diamond';$('diamondButton').classList.add('active');$('primaryButton').classList.remove('active');render()});$('variantSelect').addEventListener('change',e=>{variant=e.target.value;render()});$('tradeSearch').addEventListener('input',e=>{search=e.target.value.toLowerCase();renderTrades(selected())});window.addEventListener('resize',render);
$('qualityNote').textContent=`Metric definitions: streaks follow exit-time order (breakevens reset a streak); trades/day averages over days with at least one completed exit; time in market is trigger-to-exit for primary and signal-time-to-exit for diamond. Data checks: ${DATA.duplicatesCollapsed.toLocaleString()} repeated rows collapsed (${DATA.intraSnapshotDuplicates.toLocaleString()} repeated within a single dated snapshot); ${DATA.conflictingOutcomeKeys.toLocaleString()} signal keys had differing completed results across snapshots; ${DATA.missingUsdRows.toLocaleString()} completed rows lack a logged USD result. Conflicting keys use the latest snapshot containing a completed outcome.`;
render();
</script>
</body>
</html>'''


def main():
    if not SOURCE.is_dir():
        raise SystemExit(f"Source folder not found: {SOURCE}")
    data = load_records()
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    OUTPUT.write_text(HTML.replace("__DATA__", payload), encoding="utf-8")
    print(f"Dashboard: {OUTPUT.relative_to(ROOT)}")
    print(f"Snapshots: {data['snapshotCount']} ({data['firstSnapshot']} to {data['lastSnapshot']})")
    print(f"Rows: {data['rawRows']} raw, {data['uniqueSignals']} unique signals, {data['duplicatesCollapsed']} repeated rows collapsed")
    print(f"Completed: {data['closedLive']} live-signal and {data['closedAll']} total outcomes")
    print(f"Repeated-key outcome conflicts: {data['conflictingOutcomeKeys']}")
    print_performance_summary(data["records"], "live", "primary", "LIVE PRIMARY SIGNALS")
    print_performance_summary(data["records"], "live", "diamond", "LIVE DIAMOND SIGNALS")
    print_performance_summary(data["records"], "all", "primary", "ALL PRIMARY OUTCOMES (HISTORY + LIVE)")
    print_performance_summary(data["records"], "all", "diamond", "ALL DIAMOND OUTCOMES (HISTORY + LIVE)")


if __name__ == "__main__":
    main()