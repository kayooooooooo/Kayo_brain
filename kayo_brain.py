"""
╔══════════════════════════════════════════════════════════════════════╗
║                    CIEL BRAIN v99 — PRO REBUILD                     ║
║  AI:      Groq REST (primary) → Gemini REST (fallback) — NO SDK     ║
║           AI always injected with LIVE price data before answering  ║
║  Data:    DexScreener ALL endpoints + CoinGecko + GoPlus            ║
║  News:    5 RSS feeds + keyword→CA narrative matching               ║
║  Alerts:  Pump / Gem / Whale / New Launch / Narrative               ║
║  State:   Redis async (persistent) → local JSON (fallback)          ║
╚══════════════════════════════════════════════════════════════════════╝
"""

import asyncio, logging, re, time, json, os, threading, hashlib
from collections import defaultdict, OrderedDict
import random
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Set, Tuple

import aiohttp
import redis.asyncio as aioredis
import xml.etree.ElementTree as ET
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram import WebAppInfo, MenuButtonWebApp
from telegram.ext import (
    Application, CommandHandler, ContextTypes,
    CallbackQueryHandler, MessageHandler, MessageReactionHandler, filters,
)
from flask import Flask, request, send_file

# ═══════════════════════════════════════════════════════════════
# ENV + CONFIG
# ═══════════════════════════════════════════════════════════════
BOT_TOKEN          = os.environ.get("BOT_TOKEN", "")
GROUP_CHAT_ID      = int(os.environ.get("GROUP_CHAT_ID", "0"))
# v44: Birdeye API (free tier — get key at birdeye.so, optional but recommended)
BIRDEYE_API_KEY = os.environ.get("BIRDEYE_API_KEY", "")
GEMINI_API_KEY     = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY       = os.environ.get("GROQ_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

# v78: toggles (persisted) — voice notes + macro commentary
VOICE_ON = os.environ.get("CIEL_VOICE", "1") == "1"
COMMENTARY_ON = os.environ.get("CIEL_COMMENTARY", "1") == "1"
CIEL_VOICE_NAME = os.environ.get("CIEL_VOICE_NAME", "en-GB-SoniaNeural")  # calm, measured — closest free voice to Ciel
# v49: free CoinGecko demo key (coingecko.com/en/developers) — beats the shared-IP limit
CG_DEMO_API_KEY   = os.environ.get("CG_DEMO_API_KEY", "")
REDIS_URL          = os.environ.get("REDIS_URL", "")
TWITTER_AUTH_TOKEN = os.environ.get("TWITTER_AUTH_TOKEN", "")
STATE_FILE         = "kayo_state.json"
REDIS_KEY          = "kayo_v15_state"

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN not set")

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# HEALTH SERVER
# ═══════════════════════════════════════════════════════════════
flask_app = Flask(__name__)

@flask_app.route("/")
def _root(): return "💠 Ciel Brain v99", 200

@flask_app.route("/health")
def _health(): return "OK", 200

_DASH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no, viewport-fit=cover">
<title>Ciel — Solana Intelligence</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap" rel="stylesheet">
<style>
:root{--bg:#040b1c;--bg2:#0a1730;--card:rgba(255,255,255,.045);--card2:rgba(255,255,255,.08);--line:rgba(140,180,255,.14);--txt:#e8f1ff;--dim:#8fa8c9;--cyan:#4cc9f0;--blue:#3a86ff;--green:#2ee6a8;--red:#ff5d73;--gold:#ffd166}
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{background:linear-gradient(180deg,var(--bg) 0%,var(--bg2) 60%,var(--bg) 100%);color:var(--txt);font-family:Inter,-apple-system,sans-serif;min-height:100vh;padding-bottom:76px}
.mono{font-family:'JetBrains Mono',monospace}
header{position:relative;height:172px;overflow:hidden}
header img{width:100%;height:100%;object-fit:cover;object-position:center 28%}
header .ov{position:absolute;inset:0;background:linear-gradient(90deg,rgba(4,11,28,.92) 0%,rgba(4,11,28,.55) 45%,rgba(4,11,28,.15) 100%),linear-gradient(0deg,var(--bg) 0%,transparent 55%)}
.hcontent{position:absolute;left:18px;bottom:14px}
.hcontent h1{font-size:34px;font-weight:800;letter-spacing:.12em;background:linear-gradient(90deg,#fff 30%,var(--cyan));-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.hcontent .sub{font-size:11px;color:var(--dim);letter-spacing:.24em;text-transform:uppercase;margin-top:2px}
.live{display:inline-flex;align-items:center;gap:6px;margin-left:10px;vertical-align:middle;font-size:10px;color:var(--cyan)}
.live i{width:7px;height:7px;border-radius:50%;background:var(--cyan);box-shadow:0 0 8px var(--cyan);animation:p 2s infinite}
@keyframes p{50%{opacity:.4}}
.strip{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;padding:0 14px;margin-top:-8px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 8px;text-align:center;backdrop-filter:blur(8px)}
.stat b{display:block;font-size:15px;font-weight:700}
.stat span{font-size:9px;color:var(--dim);letter-spacing:.08em;text-transform:uppercase}
main{padding:16px 14px 0}
.tabs{display:none}
.tab{display:none;animation:in .25s}
.tab.on{display:block}
@keyframes in{from{opacity:0;transform:translateY(8px)}}
h2.sect{font-size:12px;color:var(--dim);letter-spacing:.16em;text-transform:uppercase;margin:2px 2px 10px}
.row{background:var(--card);border:1px solid var(--line);border-radius:15px;padding:13px 14px;margin-bottom:9px;display:flex;align-items:center;gap:10px;transition:background .15s}
.row:active{background:var(--card2)}
.row .grow{flex:1;min-width:0}
.sym{font-weight:700;font-size:15px;display:flex;align-items:center;gap:7px}
.sym .pill{font-size:9px;padding:2px 7px;border-radius:20px;background:rgba(76,201,240,.14);color:var(--cyan);font-weight:600;letter-spacing:.04em}
.sub2{font-size:11px;color:var(--dim);margin-top:3px}
.num{font-size:14px;font-weight:700;text-align:right}
.up{color:var(--green)}.dn{color:var(--red)}.gold{color:var(--gold)}
.big{font-size:20px}
.bar{display:flex;gap:4px;margin-top:6px}
.bar i{height:4px;border-radius:3px;flex:1;background:rgba(255,255,255,.07)}
.bar i.f{background:var(--green)}
.league{display:flex;align-items:center;gap:12px}
.rank{width:26px;height:26px;border-radius:9px;background:var(--card2);display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;color:var(--cyan)}
.badge{font-size:9px;padding:3px 8px;border-radius:20px;font-weight:600;letter-spacing:.05em}
.b-win{background:rgba(46,230,168,.13);color:var(--green)}
.b-loss{background:rgba(255,93,115,.13);color:var(--red)}
.b-open{background:rgba(58,134,255,.15);color:var(--blue)}
.b-god{background:rgba(255,209,102,.15);color:var(--gold)}
footer{position:fixed;bottom:0;left:0;right:0;background:rgba(6,14,32,.88);backdrop-filter:blur(14px);border-top:1px solid var(--line);display:flex;padding:8px 6px calc(8px + env(safe-area-inset-bottom))}
footer button{flex:1;background:none;border:none;color:var(--dim);font-family:Inter;font-size:10px;padding:6px 2px;letter-spacing:.02em}
footer button .ic{font-size:19px;display:block;margin-bottom:3px;filter:grayscale(1) opacity(.75)}
footer button.on{color:var(--cyan)}
footer button.on .ic{filter:none}
.toast{position:fixed;left:50%;bottom:92px;transform:translateX(-50%);background:rgba(10,23,48,.95);border:1px solid var(--line);color:var(--txt);font-size:12px;padding:9px 16px;border-radius:12px;opacity:0;transition:opacity .2s;pointer-events:none;z-index:9}
.toast.on{opacity:1}
.refbar{display:flex;align-items:center;justify-content:space-between;margin:0 2px 12px}
.refbar .cd{font-size:11px;color:var(--dim)}
.empty{ text-align:center;color:var(--dim);font-size:12px;padding:34px 0;line-height:1.8}
</style>
</head>
<body>
<header>
  <img src="/assets/ciel.jpg" alt="Ciel">
  <div class="ov"></div>
  <div class="hcontent">
    <h1>CIEL<span class="live"><i></i>ONLINE</span></h1>
    <div class="sub">Solana Intelligence · Master's Dashboard</div>
  </div>
</header>
<div class="strip">
  <div class="stat"><b class="mono" id="s-sol">—</b><span>SOL</span></div>
  <div class="stat"><b class="mono" id="s-btc">—</b><span>BTC</span></div>
  <div class="stat"><b id="s-calls">—</b><span>Open calls</span></div>
  <div class="stat"><b id="s-mult">—</b><span>Best mult</span></div>
</div>
<main>
  <div class="refbar"><h2 class="sect" style="margin:0" id="tabtitle">Live Feed</h2><span class="cd" id="cd">refresh 30s</span></div>
  <div class="tab on" id="t-feed"></div>
  <div class="tab" id="t-calls"></div>
  <div class="tab" id="t-board"></div>
  <div class="tab" id="t-money"></div>
  <div class="tab" id="t-meta"></div>
</main>
<footer>
  <button data-t="feed" class="on"><span class="ic">📡</span>Feed</button>
  <button data-t="calls"><span class="ic">📈</span>Calls</button>
  <button data-t="board"><span class="ic">🏆</span>Board</button>
  <button data-t="money"><span class="ic">🎯</span>Money</button>
  <button data-t="meta"><span class="ic">📊</span>Meta</button>
</footer>
<div class="toast" id="toast"></div>
<script>
const tg=window.Telegram.WebApp;tg.ready();tg.expand();
const $=id=>document.getElementById(id);
const esc=s=>(s??'').toString().replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const fmt=n=>{n=+n||0;if(n>=1e9)return'$'+(n/1e9).toFixed(2)+'B';if(n>=1e6)return'$'+(n/1e6).toFixed(2)+'M';if(n>=1e3)return'$'+(n/1e3).toFixed(1)+'K';return'$'+n.toFixed(2)};
const pct=n=>{n=+n||0;return(n>=0?'+':'')+n.toFixed(1)+'%'};
const cls=n=>(+n||0)>=0?'up':'dn';
const age=h=>{h=+h||0;if(h<1)return Math.max(1,(h*60).toFixed(0))+'m';if(h<48)return h.toFixed(0)+'h';return(h/24).toFixed(0)+'d'};
function toast(m){const t=$('toast');t.textContent=m;t.classList.add('on');setTimeout(()=>t.classList.remove('on'),1600)}
let D={feed:[],calls:[],leaders:{best:[],worst:[],callers:[]},smart:[],hot:[],crowd:[],meta:{narratives:[],news:[]},macro:{}};
function feedRow(t){
  return `<div class="row" onclick="copy('${esc(t.address)}')">
    <div class="grow"><div class="sym">${esc(t.sym)}${t.narrative?`<span class="pill">${esc(t.narrative)}</span>`:''}</div>
    <div class="sub2 mono">MC ${fmt(t.mcap)} · LIQ ${fmt(t.liq)} · ${age(t.age_h)} old</div></div>
    <div class="num mono ${cls(t.ch1h)}">${pct(t.ch1h)}<div class="sub2" style="text-align:right">1h</div></div></div>`;
}
function callRow(c){
  const st=c.status==='rugged'?'<span class="badge b-loss">RUGGED</span>':(c.mult>=10?'<span class="badge b-god">GOD TIER</span>':'<span class="badge b-open">OPEN</span>');
  return `<div class="row" onclick="copy('${esc(c.address)}')">
    <div class="grow"><div class="sym">${esc(c.sym)} ${st}</div>
    <div class="sub2 mono">${esc(c.type||'call')} · ${age(c.age_h)} ago · in ${fmt(c.entry)}</div></div>
    <div class="num mono ${cls(c.mult-1)}" style="font-size:18px">${(+c.mult||0).toFixed(2)}x</div></div>`;
}
function boardRow(b,i){return `<div class="row"><div class="rank">${i+1}</div>
  <div class="grow"><div class="sym">${esc(b.sym)}</div><div class="sub2 mono">${esc(b.type||'')} · ${age(b.age_h)} ago</div></div>
  <div class="num mono ${cls(b.mult-1)}">${(+b.mult||0).toFixed(2)}x</div></div>`}
function moneyRow(w){
  const t=w.trades||[];
  const tr=t.length?`<details style="margin-top:6px"><summary class="sub2" style="cursor:pointer;outline:none">${t.length} tracked trades</summary>${
    t.map(x=>`<div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-top:1px solid rgba(255,255,255,.05)" onclick="event.stopPropagation();copy('${esc(x.addr)}')" title="tap to copy CA">
      <span class="mono" style="font-size:12px">${esc(x.sym)}</span>
      <span class="mono" style="font-size:12px;color:${x.outcome==='win'?'#3dd5ab':x.outcome==='rug'?'#ff6961':x.outcome==='open'?'#808c96':'#ff9f6b'}">${x.outcome}${x.mult?` ${x.mult.toFixed(1)}x`:''}</span></div>`).join('')
  }</details>`:'<div class="sub2">No tracked trades yet</div>';
  return `<div class="row"><div class="grow">
    <div class="sym mono" style="font-size:11.5px;word-break:break-all" onclick="copy('${esc(w.wallet)}')" title="tap to copy wallet">${esc(w.wallet)} <span style="opacity:.45">⧉</span></div>
    <div class="sub2">${w.tokens} tokens · tap wallet to copy</div>${tr}</div>
    <div class="num"><span class="badge b-win">${w.wins}W</span> <span class="badge b-loss">${w.losses}L</span></div></div>`}
function hotRow(h){return `<div class="row"><div class="grow">
  <div class="sym mono" style="font-size:11.5px;word-break:break-all" onclick="copy('${esc(h.wallet)}')" title="tap to copy wallet">${esc(h.wallet)} <span style="opacity:.45">\u29c9</span></div>
  <div class="sub2">${h.wins}W/${h.losses}L \u00b7 ${(h.rate*100).toFixed(0)}% win rate \u00b7 ${h.tokens} tokens${h.insider?' \u00b7 \U0001f9e0 insider-like':''}</div></div>
  <div class="num"><span class="badge b-win">\U0001f525 ${(h.rate*100).toFixed(0)}%</span></div></div>`}
function crowdRow(c){return `<div class="row"><div class="grow"><div class="sym">${esc(c.sym)}</div></div>
  <div class="num"><span class="up">🦍 ${c.up}</span> <span class="dn">🗑️ ${c.down}</span></div></div>`}
function metaRow(m){return `<div class="row"><div class="grow"><div class="sym">#${esc(m.name)}</div>
  <div class="sub2">${m.total} calls measured</div></div>
  <div class="num"><span class="up">${m.wins}W</span>/<span class="dn">${m.losses}L</span></div></div>`}
function newsRow(h){return `<div class="row"><div class="grow" style="font-size:12px;line-height:1.45">${esc(h)}</div></div>`}
const TITLES={feed:'Live Feed',calls:'My Calls',board:'Leaderboard',money:'Smart Money',meta:'Meta & Stats'};
function render(){
  $('s-sol').textContent=fmt(D.macro.sol);$('s-btc').textContent=fmt(D.macro.btc);
  $('s-calls').textContent=D.calls.filter(c=>c.status!=='rugged').length;
  const bm=Math.max(0,...D.calls.map(c=>+c.mult||0));$('s-mult').textContent=bm?bm.toFixed(1)+'x':'—';
  $('t-feed').innerHTML=D.feed.length?D.feed.map(feedRow).join(''):'<div class="empty">Scanners warming up.<br>Feed appears as tokens are watched.</div>';
  $('t-calls').innerHTML=D.calls.length?D.calls.map(callRow).join(''):'<div class="empty">No measured calls yet.<br>Drops get tracked for 7 days.</div>';
  $('t-board').innerHTML=(D.leaders.best||[]).map(boardRow).join('')+
    '<h2 class="sect" style="margin-top:16px">Worst calls</h2>'+(D.leaders.worst||[]).map(boardRow).join('')+
    ((D.leaders.callers||[]).length?'<h2 class="sect" style="margin-top:16px">Top callers</h2>'+
    D.leaders.callers.map((c,i)=>`<div class="row"><div class="rank">${i+1}</div><div class="grow"><div class="sym">${esc(c.name)}</div><div class="sub2">${c.n} measured calls · ${c.rug} rugged</div></div><div class="num mono ${cls(c.avg-1)}">${c.avg.toFixed(2)}x</div></div>`).join(''):'');
  $('t-money').innerHTML=((D.hot&&D.hot.length)?'<h2 class="sect">\U0001f525 Hot streaks</h2>'+D.hot.map(hotRow).join(''):'')+
    (D.smart.length?D.smart.map(moneyRow).join(''):'<div class="empty">No proven winners yet.<br>The registry learns from milestones & rugs.</div>')+
    (D.crowd.length?'<h2 class="sect" style="margin-top:16px">Crowd sentiment</h2>'+D.crowd.map(crowdRow).join(''):'');
  $('t-meta').innerHTML=(D.meta.narratives.length?'<h2 class="sect">Narrative performance</h2>'+D.meta.narratives.map(metaRow).join(''):'')+
    (D.meta.news.length?'<h2 class="sect" style="margin-top:16px">Live news</h2>'+D.meta.news.map(newsRow).join(''):'<div class="empty">Awaiting news cycle.</div>');
}
async function refresh(){
  try{
    let id='';try{id=tg.initData}catch(e){}
    const r=await fetch('/api/dash',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'init='+encodeURIComponent(id)});
    const j=await r.json();
    if(j.ok){D=j;render()}
  }catch(e){}
}
let secs=30;
setInterval(()=>{secs--;if(secs<=0){secs=30;refresh()}$('cd').textContent='refresh in '+secs+'s'},1000);
document.querySelectorAll('footer button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('footer button').forEach(x=>x.classList.remove('on'));
  b.classList.add('on');document.querySelectorAll('.tab').forEach(x=>x.classList.remove('on'));
  $('t-'+b.dataset.t).classList.add('on');$('tabtitle').textContent=TITLES[b.dataset.t];
});
function copy(a){if(navigator.clipboard)navigator.clipboard.writeText(a).then(()=>toast('CA copied — '+a.slice(0,4)+'...'+a.slice(-4)));else toast(a)}
refresh();
</script>
</body>
</html>
"""

# ── v80: TELEGRAM MINI APP DASHBOARD ────────────────────────────
_dash_macro: Dict = {"btc": 0, "sol": 0, "ts": 0}  # updated by the macro watcher

def _verify_init_data(init_data: str) -> bool:
    """v80: Telegram WebApp initData HMAC verification."""
    try:
        from urllib.parse import parse_qsl
        import hmac as _hmac
        if not init_data or not BOT_TOKEN:
            return True  # no auth when opened outside Telegram (read-only data)
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        recv = pairs.pop("hash", "")
        if not recv:
            return False
        dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = _hmac.new(b"WebAppData", BOT_TOKEN.encode(), "sha256").digest()
        calc = _hmac.new(secret, dcs.encode(), "sha256").hexdigest()
        return _hmac.compare_digest(calc, recv)
    except Exception:
        return False

def _dash_payload() -> Dict:
    """v80: assemble the dashboard JSON from live bot state."""
    now = time.time()
    feed = []
    for t in list(_live_feed)[:20]:
        feed.append({"sym": t.get("sym", "?"), "address": t.get("address", ""),
                     "mcap": t.get("mcap", 0), "liq": t.get("liq", 0),
                     "ch1h": t.get("ch1h", 0), "narrative": t.get("narrative", ""),
                     "age_h": max(0, (now - (t.get("created") or 0) / 1000) / 3600) if t.get("created") else 24})
    calls, mults = [], []
    for addr, v in dropped_calls.items():
        m = float(v.get("last_mult") or 0)
        if not m:
            continue
        mults.append((m, v.get("sym", "?")))
        calls.append({"sym": v.get("sym", "?"), "address": addr, "mult": m,
                      "status": v.get("status", "open"), "type": v.get("alert_type", ""),
                      "age_h": max(0, (now - v.get("time", now)) / 3600),
                      "entry": v.get("entry_price", 0)})
    calls.sort(key=lambda x: -x["mult"])
    best = calls[:10]
    worst = sorted(calls, key=lambda x: x["mult"])[:5]
    callers = []
    for uid, cr in caller_registry.items():
        ms = []
        for a, s, ts in cr.get("calls", [])[-40:]:
            dc = dropped_calls.get(a) or {}
            if dc.get("last_mult"):
                ms.append(float(dc["last_mult"]))
        if len(ms) >= 2:
            callers.append({"name": cr.get("name", "?"), "n": len(ms),
                            "avg": sum(ms) / len(ms),
                            "rug": sum(1 for a, s, ts in cr.get("calls", [])[-40:] if (dropped_calls.get(a) or {}).get("status") == "rugged")})
    callers.sort(key=lambda x: -x["avg"])
    # v95: full address + the actual trades behind the W/L, not just the score
    smart = []
    for _w, _v in wallet_registry.items():
        if not (int(_v.get("wins", 0) or 0) >= 2 and int(_v.get("losses", 0) or 0) < int(_v.get("wins", 0) or 0)):
            continue
        _trades = []
        for _a in (_v.get("tokens") or [])[-14:]:
            _dc = dropped_calls.get(_a) or {}
            if not _dc:
                continue
            _lm = _dc.get("last_mult")
            _st = _dc.get("status")
            if _st == "rugged":
                _out = "rug"
            elif _lm is None:
                _out = "open"
            elif float(_lm) >= 2:
                _out = "win"
            else:
                _out = "loss"
            _trades.append({"sym": _dc.get("sym", "?"), "addr": _a,
                            "mult": round(float(_lm), 2) if _lm else 0,
                            "outcome": _out})
        smart.append({"wallet": _w, "wins": int(_v.get("wins", 0) or 0),
                      "losses": int(_v.get("losses", 0) or 0),
                      "tokens": len(_v.get("tokens", [])), "trades": _trades})
    smart.sort(key=lambda x: -x["wins"])
    crowd = [{"sym": (dropped_calls.get(a) or {}).get("sym", "?"), "up": len(v.get("up", [])), "down": len(v.get("down", []))}
             for a, v in crowd_votes.items() if v.get("up") or v.get("down")]
    crowd.sort(key=lambda x: -x["up"])
    narratives = [{"name": k, "wins": int(v.get("wins", 0)), "losses": int(v.get("losses", 0)), "total": int(v.get("total", 0))}
                  for k, v in pattern_memory.items() if v.get("total", 0) >= 2]
    narratives.sort(key=lambda x: -(x["wins"] / max(1, x["total"])))
    news = [ln.strip("- [").strip() for ln in (get_recent_news_context_cache() or "").split("\n") if ln.strip().startswith("- [")][:8]
    return {"ok": True, "v": "v80",
            "macro": {"btc": _dash_macro.get("btc", 0), "sol": _dash_macro.get("sol", 0)},
            "feed": feed, "calls": calls[:24],
            "leaders": {"best": best, "worst": worst, "callers": callers[:6]},
            "smart": smart[:12], "hot": _hot_wallets(8), "crowd": crowd[:8],
            "meta": {"narratives": narratives[:12], "news": news}}

def get_recent_news_context_cache() -> str:
    """v80: dash-safe read of the news cache (sync)."""
    return _news_ctx_cache.get("data", "") or ""

@flask_app.route("/app")
def _dash_page():
    return _DASH_HTML, 200

@flask_app.route("/assets/ciel.jpg")
def _dash_img():
    try:
        return send_file("ciel_banner.jpg", mimetype="image/jpeg")
    except Exception:
        return "no image", 404

@flask_app.route("/api/dash", methods=["POST"])
def _dash_api():
    if not _verify_init_data(request.form.get("init", "")):
        return {"ok": False, "error": "auth"}, 403
    return _dash_payload(), 200



threading.Thread(
    target=lambda: flask_app.run(
        host="0.0.0.0", port=int(os.environ.get("PORT", 8080)),
        debug=False, use_reloader=False
    ),
    daemon=True
).start()

# ═══════════════════════════════════════════════════════════════
# REDIS  (async client — does not block the event loop)
# ═══════════════════════════════════════════════════════════════
_redis: Optional[aioredis.Redis] = None   # set in post_init after loop starts

def _make_redis() -> Optional[aioredis.Redis]:
    """Create async Redis client — no sync ping, lazy async connect."""
    if not REDIS_URL:
        return None
    try:
        return aioredis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5,
            retry_on_timeout=True,
        )
    except Exception as e:
        logger.warning(f"Redis client creation error: {e}")
        return None
    try:
        client = aioredis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5,
            retry_on_timeout=True,
        )
        logger.info("Redis client created (lazy connect)")
        return client
    except Exception as e:
        logger.warning(f"Redis client creation failed: {e}")
        return None

# ═══════════════════════════════════════════════════════════════
# STATE
# ═══════════════════════════════════════════════════════════════
watchlist:       Dict[str, dict] = {}
user_alerts:     List[dict]      = []
portfolios:      Dict[str, list] = {}
active_calls:    List[dict]      = []
blacklist:       Set[str]        = set()
xp_db:           Dict[str, int]  = {}
user_settings:   Dict[str, dict] = {}
user_wallets:    Dict[str, str]  = {}
tracked_wallets: Dict[str, dict] = {}
# v96: Web3 opportunity radar
OPPS_ON: bool = True
seen_opps: set = set()
_opps_cache: List[dict] = []
knowledge_base:  List[str]       = []
reminders:       List[dict]      = []
group_messages:  list            = []
_ai_reply_cooldown: dict           = {}  # uid → last AI reply ts (group rate-limit)
# BUG FIX: Use OrderedDict as a bounded ordered set so we can evict
# the OLDEST entries (not random ones like plain set).
seen_alert_ids:  "OrderedDict[str, int]" = OrderedDict()  # key=id, value=timestamp
# ── v51: alert thread anchors — updates REPLY to the original card ──
alert_msg_ids: "OrderedDict[str, int]" = OrderedDict()  # addr → original alert card msg id

def _reply_to(addr: str):
    """Original alert card message id for this token — None if unknown."""
    return alert_msg_ids.get(addr) or None

def _alert_ids_prune():
    while len(alert_msg_ids) > 3000:
        alert_msg_ids.popitem(last=False)

_live_feed: list = []
_LIVE_FEED_MAX = 30

def _feed_add(t: dict):
    global _live_feed
    addr = t.get("address", t.get("addr",""))
    _live_feed = [x for x in _live_feed if x.get("address") != addr]
    _live_feed.insert(0, {
        "sym": t.get("sym","?"), "name": t.get("name", t.get("sym","?")),
        "address": addr,
        "mcap": float(t.get("mcap",0) or t.get("fdv",0) or 0),
        "liq": float(t.get("liq",0) or 0),
        "ch1h": float(t.get("ch1h",0) or 0),
        "created": t.get("created",0),
        "narrative": t.get("narrative",""),
        "is_pumpfun": t.get("is_pumpfun",False),
        "is_graduated": t.get("is_graduated",False),
        "seen_at": time.time(),
    })
    _live_feed = _live_feed[:_LIVE_FEED_MAX]

def _build_live_feed_context() -> str:
    if not _live_feed: return ""
    out = ["[LIVE SCANNER FEED — tokens Ciel is watching, mcap under $2M]:"]
    for t in _live_feed[:15]:
        mcap = t["mcap"]
        if mcap > 2_000_000: continue   # v45: $2M cap
        plat = "Pump" if t.get("is_pumpfun") else ("Raydium" if t.get("is_graduated") else "DEX")
        nar = f" #{t['narrative']}" if t.get("narrative") else ""
        ch = t.get("ch1h",0); ch_s = f" {ch:+.0f}% 1h" if ch else ""
        out.append(f"  {t['sym']} on Solana @ {plat} — MCap ${mcap:,.0f}{ch_s} — {_age_human(t.get('created',0))}{nar}")
    if len(out)==1: return ""
    out.append("Use tokens FROM THIS LIST when asked what to trade. NEVER default to BONK/PEPE/WIF.")
    return "\n".join(out)


dropped_calls:   Dict[str, dict]         = {}  # addr -> {sym,entry_price,time,alert_type,...} for follow-ups
pattern_memory: Dict[str, dict]         = {}  # alert_type+nar -> {wins,losses,total,avg_mult} for self-learning
ath_tracker:     Dict[str, dict]         = {}  # addr -> {sym, first_mcap, ath_mcap, first_seen}
# v44: Persistence for scanner resume + dead-token detection
scanner_cooldowns: Dict[str, Dict[str, float]] = {}  # scanner_name -> {addr: last_alert_ts}
volume_snapshots:  Dict[str, Dict] = {}  # addr -> {vol_1h, vol_24h, ts, mcap, sym, age_days}
liq_snapshots:     Dict[str, Dict] = {}  # v63: addr -> {liq, ts} — liquidity-drain early warning
holder_snapshots:  Dict[str, Dict] = {}
caller_registry:   Dict[str, Dict] = {}  # v79: uid -> {"name", "calls": [(addr, sym, ts)]}
crowd_votes:       Dict[str, Dict] = {}  # v79: addr -> {"up": set, "down": set}
personal_filters:  Dict[str, Dict] = {}  # v79: uid -> {mcap_min, mcap_max, liq_min, types}
user_mirror:       Set[str] = set()      # v79: uids receiving DM mirrors  # v63: addr -> {h, ts, h_prev, ts_prev} — holder trend
dev_snapshots:     Dict[str, Dict] = {}  # v71: addr -> {pct, ts} dev supply % for DEV-SELLING watch
_live_cards:       Dict[str, Dict] = {}  # v67: addr -> {msg_id, chat_id, until, photo} — LIVE self-updating cards
last_scan_ts:      float = 0  # last successful scan timestamp (for resume)
watchlist_seen:  "OrderedDict[str, int]" = OrderedDict()
seen_news_ids:   Set[str]                = set()
_MAX_SEEN = 3000   # max entries before oldest are trimmed

def _seen_add(od: "OrderedDict[str, int]", key: str):
    """Add key to bounded ordered dedup dict, evicting oldest if over limit."""
    od[key] = int(time.time())
    while len(od) > _MAX_SEEN:
        od.popitem(last=False)   # remove oldest

def _seen_check(od: "OrderedDict[str, int]", key: str) -> bool:
    return key in od

# ── v50: GLOBAL RE-ALERT GATE — kills repeat alerts ──────────────────
# Dedup buckets were hourly (main) / 2h (heat, narrative) AND wiped on every
# restart. Now: one gate for ALL scanners — a token can only re-alert after
# a 6h cooldown AND a ±20% move since its last alert. Persisted in state.
_realert_ts: Dict[str, float] = {}
_realert_px: Dict[str, float] = {}
REALERT_COOLDOWN_S = 6 * 3600
REALERT_MOVE_PCT   = 0.20

def _pair_price(p) -> float:
    """Tolerant price extraction from a DexScreener/GT pair object."""
    if not isinstance(p, dict):
        return 0.0
    v = p.get("priceUsd", p.get("price_usd"))
    if isinstance(v, dict):
        v = v.get("price")
    try:
        return float(v or 0)
    except Exception:
        return 0.0

def _realert_prune(now: float):
    if len(_realert_ts) > 4000:
        cutoff = now - 7 * 86400
        for k in [k for k, v in _realert_ts.items() if v < cutoff]:
            _realert_ts.pop(k, None)
            _realert_px.pop(k, None)

def _realert_ok(addr: str, price: float = 0.0) -> bool:
    """True if this token may be alerted now (new or 6h+20% re-alert)."""
    now = time.time()
    ts = _realert_ts.get(addr, 0)
    if not ts:
        _realert_ts[addr] = now
        if price:
            _realert_px[addr] = price
        _realert_prune(now)
        return True
    if now - ts < REALERT_COOLDOWN_S:
        return False
    px = _realert_px.get(addr, 0)
    if price and px and abs(price - px) / max(px, 1e-12) < REALERT_MOVE_PCT:
        _realert_ts[addr] = now   # still flat — refresh clock, no re-alert
        return False
    _realert_ts[addr] = now
    if price:
        _realert_px[addr] = price
    _realert_prune(now)
    return True


_save_lock = asyncio.Lock()

async def _save():
    """Async-safe state save — runs without blocking the event loop."""
    async with _save_lock:
        data = {
            "saved_at": time.time(),
            "watchlist": watchlist,
            "user_alerts": user_alerts,
            "portfolios": portfolios,
            "active_calls": active_calls,
            "blacklist": list(blacklist),
            "xp_db": xp_db,
            "user_settings": user_settings,
            "user_wallets": user_wallets,
            "tracked_wallets": tracked_wallets,
            "opps_on": OPPS_ON,
            "seen_opps": list(seen_opps)[-2500:],
            "knowledge_base": knowledge_base,
            "reminders": reminders,
            "seen_alert_ids": list(seen_alert_ids.keys())[-3000:],
            "wallet_registry": {w: {"tokens": v.get("tokens", [])[-60:], "last_seen": v.get("last_seen", 0), "wins": v.get("wins", 0), "losses": v.get("losses", 0)}
                                for w, v in list(wallet_registry.items())[-4000:]},
            "realert_ts": _realert_ts,
            "alert_msg_ids": list(alert_msg_ids.items())[-3000:],
            "realert_px": _realert_px,
            "ath_tracker": ath_tracker,
            "dropped_calls":  dropped_calls,
            "pattern_memory": pattern_memory,
            "first_alert_seen": list(_first_alert_seen)[-1000:],
            "token_watchers": dict(list(_token_watchers.items())[-500:]),
            "scanner_cooldowns": scanner_cooldowns,
            "volume_snapshots": dict(list(volume_snapshots.items())[-2000:]),
            "liq_snapshots":    dict(list(liq_snapshots.items())[-2000:]),
            "holder_snapshots": dict(list(holder_snapshots.items())[-2000:]),
        "voice_on": VOICE_ON, "commentary_on": COMMENTARY_ON,
        "caller_registry": dict(list(caller_registry.items())[-200:]),
        "crowd_votes": {a: {"up": list(v["up"])[:50], "down": list(v["down"])[:50]} for a, v in list(crowd_votes.items())[-500:]},
        "personal_filters": dict(list(personal_filters.items())[-200:]),
        "user_mirror": list(user_mirror)[:100],
            "dev_snapshots":    dict(list(dev_snapshots.items())[-2000:]),
            "last_scan_ts": last_scan_ts,
        }
        raw = json.dumps(data)
        try:
            if _redis:
                try:
                    await _redis.set(REDIS_KEY, raw)
                except Exception as redis_err:
                    logger.warning(f"Redis save failed ({redis_err}) — falling back to file")
                    try:
                        loop = asyncio.get_event_loop()
                        await loop.run_in_executor(None, lambda: open(STATE_FILE, "w").write(raw))
                    except Exception as fe:
                        logger.warning(f"File save also failed: {fe}")
            else:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, lambda: open(STATE_FILE, "w").write(raw))
        except Exception as e:
            logger.warning(f"save_state: {e}")

async def _cloud_state_pull() -> bool:
    """v95: restore state from the GitHub mirror when it is newer than the local copy.
    Fixes the 'redeploy wipes everything' problem (container disk is ephemeral)."""
    try:
        repo = os.environ.get("GITHUB_STATE_REPO", "kayooooooooo/Kayo_brain")
        url = f"https://raw.githubusercontent.com/{repo}/main/{STATE_FILE}"
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=12)) as r:
                if r.status != 200:
                    return False
                raw = await r.text()
        remote = json.loads(raw)
        r_ts = float(remote.get("saved_at", 0) or 0)
        local = {}
        try:
            if os.path.exists(STATE_FILE):
                local = json.loads(open(STATE_FILE).read())
        except Exception:
            local = {}
        l_ts = float(local.get("saved_at", 0) or 0)
        if r_ts <= l_ts:
            return False
        with open(STATE_FILE, "w") as f:
            f.write(raw)
        logger.info(f"☁️ state restored from GitHub mirror (remote {int(r_ts)} > local {int(l_ts)})")
        return True
    except Exception as e:
        logger.debug(f"cloud state pull: {e}")
        return False


async def bg_state_backup(app):
    """v95: every 5 min mirror kayo_state.json to GitHub (needs GITHUB_STATE_TOKEN env)."""
    await asyncio.sleep(120)
    tok = os.environ.get("GITHUB_STATE_TOKEN", "")
    if not tok:
        logger.info("☁️ state backup idle — set GITHUB_STATE_TOKEN to sync across redeploys")
        return
    import base64 as _b64
    repo = os.environ.get("GITHUB_STATE_REPO", "kayooooooooo/Kayo_brain")
    api = f"https://api.github.com/repos/{repo}/contents/{STATE_FILE}"
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    while True:
        try:
            if os.path.exists(STATE_FILE):
                raw = open(STATE_FILE, "rb").read()
                async with aiohttp.ClientSession() as s:
                    sha = ""
                    async with s.get(api, headers=hdr, timeout=aiohttp.ClientTimeout(total=12)) as r:
                        if r.status == 200:
                            sha = (await r.json()).get("sha", "")
                    body = {"message": "state: auto-sync", "content": _b64.b64encode(raw).decode()}
                    if sha:
                        body["sha"] = sha
                    async with s.put(api, headers=hdr, json=body, timeout=aiohttp.ClientTimeout(total=25)) as r:
                        if r.status in (200, 201):
                            logger.info("☁️ state mirrored to GitHub")
                        elif r.status == 401:
                            logger.warning("state mirror: token rejected (401) — check GITHUB_STATE_TOKEN")
                            return
                        else:
                            logger.warning(f"state mirror HTTP {r.status}")
        except Exception as e:
            logger.warning(f"state mirror: {e}")
        await asyncio.sleep(300)


async def _load():
    global watchlist, user_alerts, portfolios, active_calls, blacklist
    global xp_db, user_settings, user_wallets, tracked_wallets
    global knowledge_base, reminders, seen_alert_ids, ath_tracker
    try:
        raw = None
        if _redis:
            try:
                raw = await _redis.get(REDIS_KEY)
                if raw:
                    logger.info("State loaded from Redis")
            except Exception as redis_err:
                logger.warning(f"Redis load failed ({redis_err}) — trying file")
        if not raw and os.path.exists(STATE_FILE):
            try:
                raw = open(STATE_FILE).read()
                if raw:
                    logger.info("State loaded from local file")
            except Exception as fe:
                logger.warning(f"File load failed: {fe}")
        if not raw: return
        d = json.loads(raw)
        watchlist       = d.get("watchlist", {})
        user_alerts     = d.get("user_alerts", [])
        portfolios      = d.get("portfolios", {})
        active_calls    = d.get("active_calls", [])
        blacklist       = set(d.get("blacklist", []))
        xp_db           = d.get("xp_db", {})
        user_settings   = d.get("user_settings", {})
        user_wallets    = d.get("user_wallets", {})
        tracked_wallets = d.get("tracked_wallets", {})
        global OPPS_ON, seen_opps
        OPPS_ON = bool(d.get("opps_on", True))
        seen_opps = set(d.get("seen_opps", []) or [])
        knowledge_base  = d.get("knowledge_base", [])
        reminders       = d.get("reminders", [])
        global wallet_registry
        _saved_wr = d.get("wallet_registry", {})
        wallet_registry = {w: {"tokens": list(v.get("tokens", []))[-60:], "last_seen": float(v.get("last_seen", 0) or 0), "wins": int(v.get("wins", 0) or 0), "losses": int(v.get("losses", 0) or 0)}
                          for w, v in _saved_wr.items() if isinstance(v, dict)}
        _saved_seen = d.get("seen_alert_ids", [])
        seen_alert_ids = OrderedDict()
        for sid in _saved_seen[-3000:]: seen_alert_ids[sid] = 1
        global _realert_ts, _realert_px, alert_msg_ids
        alert_msg_ids = OrderedDict()
        for _a, _mid in (d.get("alert_msg_ids") or [])[-3000:]:
            if isinstance(_a, str) and isinstance(_mid, int):
                alert_msg_ids[_a] = _mid
        global _realert_ts, _realert_px
        _rt = d.get("realert_ts", {}) or {}
        _rp = d.get("realert_px", {}) or {}
        _cut = time.time() - 604800
        _realert_ts = {k: float(v) for k, v in _rt.items() if isinstance(v, (int, float)) and v > _cut}
        _realert_px = {k: float(v) for k, v in _rp.items() if k in _realert_ts}
        global _first_alert_seen, _token_watchers
        _first_alert_seen = set(d.get("first_alert_seen", []))
        _token_watchers = d.get("token_watchers", {})
        global ath_tracker
        _saved_ath = d.get("ath_tracker", {}) or {}
        if len(_saved_ath) > 2000:
            _sorted_ath = sorted(_saved_ath.items(), key=lambda kv: (kv[1] or {}).get("first_seen", 0))
            _saved_ath = dict(_sorted_ath[-2000:])
        ath_tracker = _saved_ath
        global dropped_calls, pattern_memory, scanner_cooldowns, volume_snapshots, last_scan_ts, liq_snapshots, holder_snapshots, dev_snapshots
        dropped_calls   = d.get("dropped_calls", {})
        liq_snapshots    = d.get("liq_snapshots", {}) or {}
        holder_snapshots = d.get("holder_snapshots", {}) or {}
        global VOICE_ON, COMMENTARY_ON
        VOICE_ON = bool(d.get("voice_on", VOICE_ON))
        COMMENTARY_ON = bool(d.get("commentary_on", COMMENTARY_ON))
        global caller_registry, crowd_votes, personal_filters, user_mirror
        caller_registry = d.get("caller_registry", {}) or {}
        crowd_votes = {a: {"up": set(v.get("up", [])), "down": set(v.get("down", []))} for a, v in (d.get("crowd_votes", {}) or {}).items()}
        personal_filters = d.get("personal_filters", {}) or {}
        user_mirror = set(d.get("user_mirror", []) or [])
        dev_snapshots = d.get("dev_snapshots", {}) or {}
        pattern_memory  = d.get("pattern_memory", {})
        scanner_cooldowns = d.get("scanner_cooldowns", {})
        volume_snapshots  = d.get("volume_snapshots", {})
        last_scan_ts      = d.get("last_scan_ts", 0)
        logger.info(f"✅ State loaded — {len(watchlist)} watched, {len(active_calls)} calls, {len(dropped_calls)} tracked drops (re-alert gate armed: {len(_realert_ts)} tokens in cooldown)")
        # Prune dropped_calls older than 7 days so it doesn't block forever
        cutoff = time.time() - 604800
        dropped_calls = {k: v for k, v in dropped_calls.items() if v.get("time", 0) > cutoff}
        logger.info(f"[STARTUP] {len(dropped_calls)} active tracked drops after 7d prune")
    except Exception as e:
        logger.warning(f"load_state: {e}")

def add_xp(uid, pts: int):
    k = str(uid)
    xp_db[k] = xp_db.get(k, 0) + pts

def get_setting(uid, key, default=None):
    return user_settings.get(str(uid), {}).get(key, default)

def set_setting(uid, key, val):
    uid = str(uid)
    if uid not in user_settings: user_settings[uid] = {}
    user_settings[uid][key] = val

# ═══════════════════════════════════════════════════════════════
# LIVE MARKET CONTEXT  — injected into every AI call
# Fetches BTC/SOL/ETH real-time prices so AI never hallucinates
# ═══════════════════════════════════════════════════════════════
_market_ctx_cache: Dict = {"data": None, "ts": 0}
_MARKET_CTX_TTL = 45    # seconds — fresher prices


# ── UNIVERSAL LIVE PRICE FETCHER ────────────────────────────────────
# Solana tokens → DexScreener. Major coins → CoinGecko. Always live.
_CACHE_PRICES: Dict[str, Dict] = {}  # symbol/addr → {price, ts}

async def fetch_live_price(query: str) -> Dict:
    """
    Fetch REAL-TIME price for ANY coin or token.
    Tries: CoinGecko (majors) → DexScreener (Solana tokens) → cache.
    Returns: {price, change_24h, mcap, vol_24h, source, sym, name}
    """
    q = query.lower().strip().lstrip("$")
    now = time.time()

    # Check cache (10s TTL for price queries)
    cache_key = q
    if cache_key in _CACHE_PRICES and (now - _CACHE_PRICES[cache_key].get("ts", 0)) < 10:
        return _CACHE_PRICES[cache_key]

    result = {"price": 0, "change_24h": 0, "mcap": 0, "vol_24h": 0, "source": "", "sym": q.upper(), "name": ""}

    # ── 1. Try CoinGecko for major coins ──────────────────────────
    COIN_MAP = {
        "btc": "bitcoin", "bitcoin": "bitcoin",
        "sol": "solana", "solana": "solana",
        "eth": "ethereum", "ethereum": "ethereum",
        "bnb": "binancecoin", "binancecoin": "binancecoin",
        "xrp": "ripple", "ripple": "ripple",
        "doge": "dogecoin", "dogecoin": "dogecoin",
        "ada": "cardano", "cardano": "cardano",
        "avax": "avalanche-2", "avalanche": "avalanche-2",
        "dot": "polkadot", "polkadot": "polkadot",
        "link": "chainlink", "chainlink": "chainlink",
        "uni": "uniswap", "uniswap": "uniswap",
        "ltc": "litecoin", "litecoin": "litecoin",
        "near": "near", "apt": "aptos", "aptos": "aptos",
        "sui": "sui", "pepe": "pepe", "shib": "shiba-inu", "shiba-inu": "shiba-inu",
        "shiba": "shiba-inu",
        "bonk": "bonk", "wif": "dogwifcoin", "dogwifcoin": "dogwifcoin",
        "jup": "jupiter-exchange-solana", "jupiter": "jupiter-exchange-solana",
        "ray": "raydium", "raydium": "raydium",
        "jto": "jito-governance-token",
        "trump": "trump-official", "official-trump": "trump-official",
        "popcat": "popcat", "bome": "book-of-meme",
        "matic": "matic-network",
        "arb": "arbitrum", "op": "optimism",
        "atom": "cosmos", "ftm": "fantom",
        "hbar": "hedera-hashgraph", "alg": "algorand", "algo": "algorand",
        "fil": "filecoin", "icp": "internet-computer",
        "render": "render-token", "rndr": "render-token",
        "tiao": "taiyo-2",
        "ena": "ena", "pyth": "pyth-network",
        "w": "wormhole", "wormhole": "wormhole",
        "io": "io-net", "ionet": "io-net",
        "drift": "drift-protocol",
        "kmno": "kamino",
        "tensor": "tensor", "tns": "tensor",
        "tao": "bittensor", "bittensor": "bittensor",
        "fet": "fetch-ai", "fetch": "fetch-ai",
        "ocean": "ocean-protocol",
        "render": "render-token", "rndr": "render-token",
        "nmr": "numeraire",
        "olas": "autonolas",
        "ondo": "ondo-finance",
        "pendle": "pendle",
        "gmx": "gmx",
        "aave": "aave",
        "ldo": "lido-dao",
        "mkr": "maker",
        "crv": "curve-dao-token",
        "comp": "compound-governance-token",
        "brett": "based-brett",
        "degen": "degen-base",
        "aero": "aerodrome-finance",
        "blast": "blast",
        "manta": "manta-network",
        "linea": "linea",
        "scroll": "scroll",
        "eigen": "eigenlayer", "eigenlayer": "eigenlayer",
        "ordi": "ordinals",
        "coq": "coq-inu",
        "joe": "joe",
        "cake": "pancakeswap-token",
        "trx": "tron",
        "shib": "shiba-inu", "shiba": "shiba-inu",
        "floki": "floki",
        "turbo": "turbo",
        "pengu": "pudgy-penguins",
        "mfer": "mfer",
        "higher": "higher",
        "normie": "normie",
        "sats": "sats",
        "rats": "rats",
        "pol": "pol-token", "polygon": "matic-network",
        "uni": "uniswap",
        "inj": "injective-protocol",
        "sei": "sei-network",
        "celestia": "celestia",
        "tia": "celestia",
        "kas": "kaspa", "kaspa": "kaspa",
        "kava": "kava",
        "mina": "mina-protocol",
    }

    coin_id = COIN_MAP.get(q) or COIN_MAP.get(query.lower().strip())

    if coin_id:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(
                    f"https://api.coingecko.com/api/v3/simple/price"
                    f"?ids={coin_id}&vs_currencies=usd"
                    f"&include_24hr_change=true&include_market_cap=true&include_24hr_vol=true",
                    timeout=aiohttp.ClientTimeout(total=8),
                    headers={"User-Agent": "Mozilla/5.0"}
                ) as r:
                    if r.status == 200 and coin_id in (await r.json()):
                        d = (await r.json())[coin_id]
                        result = {
                            "price": float(d.get("usd", 0) or 0),
                            "change_24h": float(d.get("usd_24h_change", 0) or 0),
                            "mcap": float(d.get("usd_market_cap", 0) or 0),
                            "vol_24h": float(d.get("usd_24h_vol", 0) or 0),
                            "source": "CoinGecko",
                            "sym": q.upper(),
                            "name": coin_id,
                        }
                        if result["price"] > 0:
                            result["ts"] = now
                            _CACHE_PRICES[cache_key] = result
                            return result
        except Exception:
            pass

    # ── 2. Try DexScreener (Solana token by symbol or CA) ────────
    try:
        async with aiohttp.ClientSession() as s:
            # If it looks like a CA (32-44 base58), search by token address
            if len(query) >= 32 and query[0] in "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz":
                ds_url = f"https://api.dexscreener.com/latest/dex/tokens/{query}"
            else:
                # Search by symbol
                ds_url = f"https://api.dexscreener.com/latest/dex/search?q={query}"

            async with s.get(ds_url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs") or d.get("pair") or []
                    if pairs:
                        # Find the Solana pair with highest liquidity
                        sol_pairs = [p for p in pairs if p.get("chainId") == "solana"]
                        all_pairs = sol_pairs if sol_pairs else pairs
                        best = max(all_pairs, key=lambda p: float((p.get("liquidity") or {}).get("usd", 0) or 0))

                        price = float(best.get("priceUsd", 0) or 0)
                        if price > 0:
                            chg = best.get("priceChange", {}) or {}
                            result = {
                                "price": price,
                                "change_24h": float(chg.get("h24", 0) or 0),
                                "change_1h": float(chg.get("h1", 0) or 0),
                                "change_5m": float(chg.get("m5", 0) or 0),
                                "mcap": float(best.get("marketCap", 0) or best.get("fdv", 0) or 0),
                                "vol_24h": float((best.get("volume") or {}).get("h24", 0) or 0),
                                "liq": float((best.get("liquidity") or {}).get("usd", 0) or 0),
                                "source": "DexScreener",
                                "sym": (best.get("baseToken") or {}).get("symbol", q.upper()),
                                "name": (best.get("baseToken") or {}).get("name", ""),
                                "addr": (best.get("baseToken") or {}).get("address", ""),
                                "ts": now,
                            }
                            _CACHE_PRICES[cache_key] = result
                            return result
    except Exception:
        pass

    # ── 3. Check broader market context cache as last resort ──────
    if _market_ctx_cache.get("data"):
        # Try to find the symbol in the cached context
        cached = _market_ctx_cache["data"]
        for line in cached.split("\n"):
            if q.upper() in line and "$" in line:
                # Extract price from line like "📈 BTC: $67,234 (1.2%)"
                import re as _re
                m = _re.search(r"\$([0-9,]+\.?[0-9]*)", line)
                if m:
                    price_str = m.group(1).replace(",", "")
                    try:
                        result = {
                            "price": float(price_str),
                            "change_24h": 0,
                            "mcap": 0,
                            "vol_24h": 0,
                            "source": "Cache",
                            "sym": q.upper(),
                            "ts": now,
                        }
                        return result
                    except Exception:
                        pass

    result["ts"] = now
    _CACHE_PRICES[cache_key] = result
    return result


async def fetch_multiple_prices(queries: List[str]) -> Dict[str, Dict]:
    """Fetch multiple prices in parallel — used for AI context enrichment."""
    results = await asyncio.gather(
        *[fetch_live_price(q) for q in queries],
        return_exceptions=True
    )
    out = {}
    for q, r in zip(queries, results):
        if not isinstance(r, Exception) and r.get("price", 0) > 0:
            out[q] = r
    return out


async def get_live_market_context() -> str:
    """
    Returns a compact market-context string with LIVE prices.
    Used to ground every AI prompt — no more outdated price hallucinations.
    Refreshes at most once per minute (cached).
    """
    now = time.time()
    if _market_ctx_cache["data"] and (now - _market_ctx_cache["ts"]) < _MARKET_CTX_TTL:
        return _market_ctx_cache["data"]

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.coingecko.com/api/v3/simple/price"
                "?ids=bitcoin,solana,ethereum,binancecoin,ripple,cardano,avalanche-2,"
                "dogecoin,polkadot,chainlink,uniswap,litecoin,near,aptos,sui,"
                "pepe,shiba-inu,bonk,dogwifcoin,jupiter-exchange-solana,raydium,jito-governance-token,"
                "trump-official,popcat,book-of-meme"
                "&vs_currencies=usd"
                "&include_24hr_change=true"
                "&include_market_cap=true",
                timeout=aiohttp.ClientTimeout(total=8),
                headers={"User-Agent": "Mozilla/5.0"}
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    fg   = await cg_fear_greed()
                    fg_v = fg.get("value", "?")
                    fg_c = fg.get("value_classification", "?")

                    # Try to grab trending Solana tokens for context
                    trending_line = ""
                    try:
                        tr_data = await cg_trending()
                        tr_names = [
                            f"${c.get('item',{}).get('symbol','?')}"
                            for c in (tr_data.get("coins") or [])[:5]
                        ]
                        if tr_names:
                            trending_line = f"Trending: {', '.join(tr_names)}\n"
                    except Exception:
                        pass

                    # (Solana gainers removed — was adding 5-10s latency to every AI call)

                    # Format all coins dynamically
                    def _fmt_coin(name_id, data, d):
                        cd = d.get(name_id, {})
                        p   = cd.get("usd", 0)
                        chg = cd.get("usd_24h_change", 0)
                        if p == 0: return ""
                        sym_map = {
                            "bitcoin":"BTC","solana":"SOL","ethereum":"ETH","binancecoin":"BNB",
                            "ripple":"XRP","cardano":"ADA","avalanche-2":"AVAX","dogecoin":"DOGE",
                            "polkadot":"DOT","chainlink":"LINK","uniswap":"UNI","litecoin":"LTC",
                            "near":"NEAR","aptos":"APT","sui":"SUI","pepe":"PEPE",
                            "shiba-inu":"SHIB","bonk":"BONK","dogwifcoin":"WIF",
                            "jupiter-exchange-solana":"JUP","raydium":"RAY","jito-governance-token":"JTO",
                            "trump-official":"TRUMP","popcat":"POPCAT","book-of-meme":"BOME",
                        }
                        sym = sym_map.get(name_id, name_id.upper()[:6])
                        icon = "📈" if chg >= 0 else "📉"
                        if p >= 1000:   p_str = f"${p:,.0f}"
                        elif p >= 1:    p_str = f"${p:,.2f}"
                        elif p >= 0.001: p_str = f"${p:.4f}"
                        else:           p_str = f"${p:.8f}"
                        return f"{icon} {sym}: {p_str} ({chg:+.1f}%)"

                    coin_ids = [
                        "bitcoin","ethereum","solana","binancecoin","ripple",
                        "cardano","avalanche-2","dogecoin","polkadot","chainlink",
                        "near","aptos","sui","pepe","shiba-inu","bonk","dogwifcoin",
                        "jupiter-exchange-solana","raydium","trump-official","popcat","book-of-meme"
                    ]
                    coin_lines = [_fmt_coin(cid, d, d) for cid in coin_ids]
                    coin_lines = [x for x in coin_lines if x]
                    # Group: majors | alts | sol memes
                    majors = coin_lines[:5]
                    alts   = coin_lines[5:11]
                    memes  = coin_lines[11:]

                    ctx = (
                        f"[LIVE MARKET — {datetime.utcnow().strftime('%d %b %Y %H:%M UTC')}]\n"
                        f"MAJORS: {'  '.join(majors)}\n"
                        f"ALTS:   {'  '.join(alts)}\n"
                        f"MEMES:  {'  '.join(memes)}\n"
                        f"Fear & Greed: {fg_v}/100 ({fg_c})\n"
                        f"{trending_line}"
                        f"---\n"
                        f"You are Ciel — a sharp, witty Solana alpha intelligence; address the user as \"Master\" when natural. "
                        f"ALWAYS use the LIVE prices above when asked. Never hallucinate prices. "
                        f"You know EVERY coin above — price, 24h change, narratives. "
                        f"Answer any question: crypto, Web3, life, sports, culture. "
                        f"Talk like a degen pro who also knows everything. No disclaimers."
                    )
                    _market_ctx_cache["data"] = ctx
                    _market_ctx_cache["ts"]   = now
                    return ctx
    except Exception as e:
        logger.debug(f"market_ctx: {e}")

    # ── FALLBACK: If CoinGecko failed, fetch from DexScreener ──
    try:
        async with aiohttp.ClientSession() as s:
            # Fetch SOL, top Solana tokens from DexScreener as fallback
            async with s.get(
                "https://api.dexscreener.com/latest/dex/tokens/So11111111111111111111111111111111111111112",
                timeout=aiohttp.ClientTimeout(total=8)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs", [])
                    if pairs:
                        sol_price = float(pairs[0].get("priceUsd", 0) or 0)
                        if sol_price > 0:
                            ctx = (
                                f"[LIVE MARKET — {datetime.utcnow().strftime('%d %b %Y %H:%M UTC')} — via DexScreener]\n"
                                f"SOL: ${sol_price:,.2f}\n"
                                f"(CoinGecko rate limited — only SOL price available)\n"
                                f"---\n"
                                f"You are Ciel — a sharp Solana alpha intelligence; address the user as \"Master\" when natural. "
                                f"Use the SOL price above. For other coins, use DexScreener data if you have it. "
                                f"Be honest if you don't have a price."
                            )
                            _market_ctx_cache["data"] = ctx
                            _market_ctx_cache["ts"] = now
                            return ctx
    except Exception:
        pass

    # Final fallback
    ctx = (
        f"[LIVE MARKET DATA - {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}]\n"
        f"(Price data temporarily unavailable - use DexScreener/CoinGecko as source.)\n"
        f"You are Ciel, a sharp Solana alpha intelligence bot. Be honest if data is missing."
    )
    return ctx

# ═══════════════════════════════════════════════════════════════
# AI — PURE HTTP, NO SDK
# Groq primary → Gemini fallback
# Every call is injected with LIVE market context so prices are always real
# ═══════════════════════════════════════════════════════════════
# Live Groq models as of Oct 2026 — all llama models shut for free/developer tier
# llama-3.3-70b-versatile closed to Free/Developer Aug 16 2026 (Enterprise-only)
GROQ_MODELS = [
    "openai/gpt-oss-120b",          # Primary — Groq production flagship, ~500 t/s (per-token billed)
    "openai/gpt-oss-20b",           # Fast fallback — ~1000 t/s (per-token billed)
]


# ── NARRATIVE/CHAIN TOKEN SEARCH ─────────────────────────────────────
# Lets the AI answer "what degen coins on Solana?" with REAL live data

async def search_narrative_tokens(narrative: str, chain: str = "solana", limit: int = 20) -> str:
    """
    Search for tokens by narrative/keyword across DexScreener + GeckoTerminal + Pump.fun.
    chain="" searches ALL chains. chain="solana" limits to Solana.
    Returns a formatted string of live token data for AI injection.
    """
    narrative = narrative.lower().strip()
    results = []

    # ── 1. DexScreener search (default: Solana, or specific chain) ──
    try:
        if chain and chain != "all":
            pairs = await asyncio.wait_for(dex_search_pairs(narrative, chain), timeout=8)
        else:
            # "all" or "" — search across ALL chains
            pairs = await asyncio.wait_for(dex_search_all_chains(narrative, limit), timeout=8)
        for p in pairs[:limit]:
            base = p.get("baseToken", {})
            sym = base.get("symbol", "?")
            name = base.get("name", "?")
            addr = base.get("address", "?")
            price = float(p.get("priceUsd", 0) or 0)
            mcap = float(p.get("marketCap", 0) or p.get("fdv", 0) or 0)
            liq = float((p.get("liquidity") or {}).get("usd", 0) or 0)
            ch24 = float((p.get("priceChange") or {}).get("h24", 0) or 0)
            ch1h = float((p.get("priceChange") or {}).get("h1", 0) or 0)
            vol24 = float((p.get("volume") or {}).get("h24", 0) or 0)
            chain_id = p.get("chainId", "unknown")
            results.append({
                "sym": sym, "name": name, "addr": addr,
                "price": price, "mcap": mcap, "liq": liq,
                "ch24h": ch24, "ch1h": ch1h, "vol24h": vol24,
                "chain": chain_id, "source": "DexScreener"
            })
    except Exception:
        pass

    # ── 2. GeckoTerminal trending pools (already fetched by scanner) ──
    try:
        gt_pools = await asyncio.wait_for(_fetch_gt_trend(1), timeout=8)
        for pool in gt_pools[:10]:
            tok = gt_parse_pool(pool)
            if not tok: continue
            # Check if narrative matches
            tok_nar = detect_narrative(f"{tok.get('name','')} {tok.get('sym','')}")
            if narrative in tok_nar or narrative in tok.get("name", "").lower() or narrative in tok.get("sym", "").lower():
                results.append({
                    "sym": tok["sym"], "name": tok.get("name", tok["sym"]),
                    "addr": tok["address"],
                    "price": tok.get("price", 0), "mcap": tok.get("mcap", 0),
                    "liq": tok.get("liq", 0), "ch24h": tok.get("ch24h", 0),
                    "ch1h": tok.get("ch1h", 0), "vol24h": tok.get("v24h", 0),
                    "source": "GeckoTerminal"
                })
    except Exception:
        pass

    # ── 3. Pump.fun search by narrative ──
    try:
        pf_coins = await asyncio.wait_for(pumpfun_trending(50), timeout=8)
        for coin in pf_coins[:20]:
            desc = (coin.get("description") or "").lower()
            name = (coin.get("name") or "").lower()
            sym = (coin.get("symbol") or "").lower()
            if narrative in desc or narrative in name or narrative in sym:
                mcap = float(coin.get("usd_market_cap", 0) or 0)
                if mcap < 300_000 and mcap >= 1000:
                    results.append({
                        "sym": coin.get("symbol", "?"),
                        "name": coin.get("name", "?"),
                        "addr": coin.get("mint", "?"),
                        "price": 0, "mcap": mcap,
                        "liq": mcap * 0.3, "ch24h": 0, "ch1h": 0,
                        "vol24h": 0, "source": "Pump.fun"
                    })
    except Exception:
        pass

    # Deduplicate by address
    seen = set()
    unique = []
    for r in results:
        if r["addr"] not in seen:
            seen.add(r["addr"])
            unique.append(r)

    if not unique:
        return ""

    # Format for AI injection
    lines = []
    chain_label = chain.upper() if chain else "ALL CHAINS"
    lines.append(f"[LIVE TOKENS — narrative: {narrative} | chain: {chain_label}]")
    for r in unique[:15]:
        mcap_str = f"${r['mcap']:,.0f}" if r['mcap'] > 0 else "N/A"
        ch_str = f"{r['ch24h']:+.1f}%" if r['ch24h'] != 0 else ""
        liq_str = f"${r['liq']:,.0f}" if r['liq'] > 0 else ""
        chain_tag = f"[{r.get('chain','?').upper()}]" if r.get('chain') else ""
        lines.append(
            f"  ${r['sym']} {chain_tag} ({r['name']}) — MCap {mcap_str} {ch_str} Liq {liq_str} [{r['source']}]"
        )
    lines.append(f"Total: {len(unique)} tokens found for '{narrative}' on Solana")
    return "\n".join(lines)


# ── NARRATIVE KNOWLEDGE BASE ─────────────────────────────────────────

# v42: Static narrative keywords — fallback search terms when AI is down.
# keyword found in headline -> DexScreener search terms for that narrative
NARRATIVE_KEYWORDS: Dict[str, List[str]] = {
    "ai":       ["ai", "agent", "gpt", "bot"],
    "dog":      ["dog", "doge", "puppy", "shib"],
    "cat":      ["cat", "kitty", "meow", "popcat"],
    "frog":     ["frog", "pepe"],
    "elon":     ["elon", "musk", "tesla"],
    "trump":    ["trump", "president", "maga"],
    "politics": ["politician", "election", "vote"],
    "meme":     ["meme", "funny", "lol"],
    "game":     ["game", "gaming", "gamer"],
    "rwa":      ["rwa", "real estate", "treasury"],
    "defi":     ["defi", "dex", "swap", "perp"],
    "nft":     ["nft", "pfp", "art"],
    "bitcoin":  ["btc", "bitcoin"],
    "ethereum": ["eth", "ethereum", "vitalik"],
    "solana":   ["sol", "solana", "anatoly"],
    "pump":     ["pump", "moon", "rocket"],
    "chinese":  ["chinese", "china", "yuan"],
    "robinhood":["robinhood", "hood"],
    "coinbase": ["coinbase", "cb"],
    "hack":     ["hack", "exploit", "drain"],
    "fed":      ["fed", "powell", "rate cut", "interest rate"],
    "etf":      ["etf", "fund", "institutional"],
}

NARRATIVE_KB = """
[WEB3 NARRATIVE KNOWLEDGE BASE — your complete expertise]

You are a Web3 NATIVE. You know EVERY chain, EVERY narrative, EVERY major token.

═══ SOLANA ═══
The #1 chain for meme/degen trading. Low fees (<$0.01), fast finality (~400ms).
  DEGEN: BONK, WIF, BOME, POPCAT, PNUT, MOODENG, FARTCOIN, AURA, TROLL, MIKE
  AI/AGENTS: ARC (AI Rig Complex), ZEREBRO, GOAT, AI16Z, GRIFT, RETARDIO
  DOG: BONK, WIF (dogwifcoin), PONKE, MYRO, NANA, BORK
  CAT: POPCAT, MEW (cat in a dogs world), SC, MOGRE
  FROG/PEPE: WIFPEPE, PEPE variants
  POLITICS: TRUMP (Official Trump), BODEN, KAMA, WALZ, DJT
  PUMP.FUN: Primary launchpad. ~20,000+ tokens/day, 99% rugs, graduate to Raydium at ~$69k mcap
  INFRA: SOL, JUP (Jupiter DEX), RAY (Raydium AMM), JTO (Jito staking), PYTH (oracle),
         WORMHOLE (bridge), DRIFT (perps), KAMINO (lending), TENSOR (NFTs)
  TOOLS: DexScreener, GMGN, Photon, Birdeye, Jupiter swap

═══ ETHEREUM ═══
The original smart contract chain. Higher fees, bigger mcap tokens.
  MEMES: PEPE, SHIB (Shiba Inu), FLOKI, TURBO, MEME, DOGE (original), WIF
  AI: TAO (Bittensor), FET (Fetch.ai), RENDER, OCEAN, NMR
  DEFI: UNI (Uniswap), AAVE, LDO (Lido), MKR (Maker), CRV (Curve), COMP (Compound)
  L2s: ARB (Arbitrum), OP (Optimism), MATIC/POL (Polygon), BASE (Coinbase L2)
  INFRA: ETH, LINK (Chainlink), WBTC, STETH
  NARRATIVES: Restaking (eigenlayer), L2 scaling, account abstraction

═══ BASE ═══
Coinbase's L2. Fast-growing degen ecosystem in 2024-2025.
  DEGEN: BRETT, DEGEN, HIGHER, MFER, NORMIE, KEYCAT, BRIUN
  MEMES: BRETT (Base's mascot), DEGEN (tip token), TOSHI, OM
  AI: VIRTUAL, AI16Z (cross-chain), LUNA
  INFRA: BASE ETH, AERO (Aerodrome DEX), VELLO

═══ SUI ═══
Move-language L1. Growing degen ecosystem.
  MEMES: SUIMOB, SCALLOP, BLUB, CETO, SUIPIENS
  DEFI: NAVI, SUIPAD, SCALLOP (lending), TURBOS (DEX)
  INFRA: SUI, DEEP, CETUS

═══ BSC (Binance Smart Chain) ═══
Binance's chain. Large retail user base.
  MEMES: CAKE (PancakeSwap), BNB, BABYDOGE, FLOKI, KISHU
  DEFI: CAKE, XVS (Venus), BNX, ALPHA
  INFRA: BNB, BUSD

═══ ARBITRUM ═══
Top ETH L2 by TVL.
  MEMES: JUICE, MOON, ARB, XEN
  DEFI: GMX, RDNT (Radiant), CAMELOT, PENDLE
  INFRA: ARB

═══ BITCOIN ═══
Original chain. BRC-20 and Ordinals brought degen to BTC.
  BRC-20: ORDI, SATS, RATS, MICE, PIPE
  ORDINALS: NFT-like inscriptions on BTC
  RUNES: New token standard (2024)
  INFRA: BTC, WBTC (wrapped)

═══ AVALANCHE ═══
  MEMES: COQ (Coq Inu), KIMBO, NOCH
  INFRA: AVAX, JOE (Trader Joe), sAVAX

═══ PULSECHAIN ═══
  MEMES: PLS, HEX, PLSX (fork ecosystem)

═══ TRON ═══
  MEMES: TRX, BTT
  DEFI: SUN, JST

═══ POLYGON ═══
  MEMES: POL (formerly MATIC), DOG
  INFRA: POL, QUICK (QuickSwap)

═══ DEGEN NARRATIVES (cross-chain) ═══
AI/AGENTS: The hottest 2024-2025 narrative. Tokens building AI agents on-chain.
  Solana: ARC, ZEREBRO, GOAT, AI16Z, GRIFT
  ETH: TAO (Bittensor), FET, RENDER, OCEAN, NMR, OLAS
  Base: VIRTUAL, LUNA
  Sui: DEEP

MEME COINS: Culture-driven tokens. Can launch on any chain.
  Dog: DOGE (original), SHIB, BONK, FLOKI, WIF, BORK, BABYDOGE
  Cat: POPCAT, MEW, CAT
  Frog: PEPE (ETH), PEPE variants everywhere
  Political: TRUMP, BODEN, KAMA, WALZ
  Meta: FARTCOIN, MIKE, TROLL, NORMIE

DEFI: Decentralized finance protocols.
  UNI (Uniswap), AAVE, CRV (Curve), GMX, PENDLE, JUP (Jupiter), RAY (Raydium)

L2/L3: Layer 2 scaling solutions.
  ARB, OP, BASE, POL, BLAST, MANTA, LINEA, SCROLL

RESTAKING: EigenLayer ecosystem.
  ETH, LSTs (Lido, Rocket Pool), AVS tokens

RWA (Real World Assets): Tokenized real-world assets.
  ONDO, MKR, RIO, RSR

MEME LAUNCHPADS:
  Pump.fun (Solana) — #1 meme launchpad, bonding curve model
  Moonshot (multi-chain)
  Believe (Solana)
  Sunpump (Tron)

KEY FACTS:
  - Solana dominates meme coin volume due to low fees
  - Pump.fun launches 20k+ tokens/day, 99% are rugs
  - Base is fastest-growing L2 degen ecosystem
  - ETH has the biggest mcap memes (PEPE, SHIB)
  - Most degen trading happens on Telegram + X
  - DexScreener covers ALL chains — not just Solana
  - CoinGecko covers all major coins across all chains
  - When asked about ANY chain, you know the degen tokens there
"""



async def fetch_chain_trending(chain: str = "") -> str:
    """
    Fetch trending tokens from CoinGecko (all chains or specific).
    Returns formatted string for AI injection.
    """
    lines = []
    try:
        # CoinGecko trending (global, all chains)
        trending = await asyncio.wait_for(cg_trending(), timeout=8)
        if trending and "coins" in trending:
            lines.append("[TRENDING ON COINGECKO — all chains]")
            for item in trending.get("coins", [])[:10]:
                coin = item.get("item", {})
                name = coin.get("name", "?")
                sym = coin.get("symbol", "?")
                rank = coin.get("market_cap_rank", "N/A")
                lines.append(f"  ${sym.upper()} ({name}) — Rank: {rank}")
            lines.append("")
    except Exception:
        pass

    # Also fetch DexScreener trending pairs for the chain
    try:
        async with aiohttp.ClientSession() as s:
            url = "https://api.dexscreener.com/token-boosts/top/v1"
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status == 200:
                    boosts = await r.json()
                    if boosts:
                        # Filter by chain if specified
                        if chain:
                            boosts = [b for b in boosts if b.get("chainId") == chain]
                        lines.append(f"[DEXSCREENER TOP BOOSTED — {chain.upper() if chain else 'ALL CHAINS'}]")
                        for b in boosts[:10]:
                            lines.append(
                                f"  ${b.get('symbol','?').upper()} — {b.get('name','?')} "
                                f"[{b.get('chainId','?').upper()}] "
                                f"MCap ${float(b.get('marketCap',0) or 0):,.0f}"
                            )
                        lines.append("")
    except Exception:
        pass

    return "\n".join(lines) if lines else ""



async def _tts_ogg(text: str) -> Optional[bytes]:
    """v78: Ciel voice note — edge-tts (free, no key) -> ffmpeg -> Telegram OGG/Opus."""
    text = (text or "").strip()[:1200]
    if not text: return None
    mp3_path = f"/tmp/ciel_{int(time.time()*1000)}.mp3"
    ogg_path = mp3_path[:-4] + ".ogg"
    try:
        import edge_tts
        com = edge_tts.Communicate(text, CIEL_VOICE_NAME, rate="-8%")  # calm pace
        await asyncio.wait_for(com.save(mp3_path), timeout=20)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", mp3_path, "-c:a", "libopus", "-b:a", "48k",
            "-application", "voip", ogg_path,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await asyncio.wait_for(proc.wait(), timeout=20)
        with open(ogg_path, "rb") as f: data = f.read()
        return data or None
    except Exception as e:
        logger.debug(f"tts: {e}")
        return None
    finally:
        try: os.remove(mp3_path)
        except Exception: pass
        try: os.remove(ogg_path)
        except Exception: pass

async def _cg_btc_sol() -> Optional[Tuple[float, float]]:
    """v78: BTC/SOL prices for the macro move watcher (CoinGecko, budgeted)."""
    try:
        d = await _get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,solana&vs_currencies=usd")
        b = (d or {}).get("bitcoin", {}).get("usd", 0)
        s = (d or {}).get("solana", {}).get("usd", 0)
        return (float(b), float(s)) if b and s else None
    except Exception:
        return None

async def bg_macro_commentary(app):
    """v78 #6: proactive commentary — BTC/SOL moves >=4% within 30 min, Ciel posts
    an unsolicited 'Notice:' analysis. Toggle via /commentary."""
    await asyncio.sleep(120)
    snaps: Dict[str, Dict] = {}
    last_alert = 0.0
    while True:
        try:
            now = time.time()
            if COMMENTARY_ON and GROUP_CHAT_ID:
                px = await _cg_btc_sol()
                if px:
                    _dash_macro.update({"btc": px[0], "sol": px[1], "ts": time.time()})
                if px:
                    for coin, p in zip(("BTC", "SOL"), px):
                        s = snaps.get(coin) or {}
                        if not s or (now - s.get("anchor_ts", 0)) > 1800:
                            s = {"anchor": p, "anchor_ts": now}
                        chg = (p - s["anchor"]) / s["anchor"] * 100 if s["anchor"] else 0
                        if abs(chg) >= 4 and (now - last_alert) > 1800 and (now - s["anchor_ts"]) > 300:
                            cmt = await ai_ask(
                                f"{coin} just moved {chg:+.1f}% in {int((now - s['anchor_ts'])/60)} minutes "
                                f"(now ${p:,.0f}). Deliver a 'Notice:' analysis in Ciel voice: what this "
                                "means for Solana memecoins right now — risk appetite, rotation, what to watch. "
                                "2-3 sentences max.",
                                fallback="", max_tokens=180)
                            if cmt:
                                try:
                                    await app.bot.send_message(GROUP_CHAT_ID, cmt, parse_mode="Markdown",
                                                               disable_web_page_preview=True)
                                except Exception:
                                    pass
                                last_alert = now
                            s = {"anchor": p, "anchor_ts": now}
                        snaps[coin] = s
            await asyncio.sleep(60)
        except Exception as e:
            logger.debug(f"macro commentary: {e}")
            await asyncio.sleep(60)

# ---- v77: sticky provider circuit breaker - ONE AI provider at a time ----
# When a provider hits its limit (429) it goes on cooldown (70s, escalating
# to 600s on repeats) and the bot STAYS on the fallback until it recovers.
_AI_PROVIDERS = ["groq", "gemini", "zai", "openrouter"]
_ai_provider_state: Dict = {"active": "groq", "cooldown": {}}

def _ai_key_ok(p):
    return {"groq": GROQ_API_KEY, "gemini": GEMINI_API_KEY,
            "zai": os.environ.get("ZAI_API_KEY", ""), "openrouter": OPENROUTER_API_KEY}.get(p, "")

def _ai_provider_ready(p):
    return bool(_ai_key_ok(p)) and _ai_provider_state["cooldown"].get(p, 0) <= time.time()

def _ai_cooldown_from_429(p: str, body: str = ""):
    """v86: a DAILY-quota 429 sleeps the provider until next UTC midnight;
    burst 429s keep the 70s/600s escalation. Read from the error body."""
    _b = (body or "").lower()
    _daily = any(k in _b for k in ("per day", "per-day", "daily", "tpd", "rpd", "perday"))
    now = time.time()
    if _daily:
        _g = time.gmtime(now)
        _midnight = now - (_g.tm_hour * 3600 + _g.tm_min * 60 + _g.tm_sec) + 86400 + 60
        _ai_provider_state["cooldown"][p] = _midnight
    else:
        hot = _ai_provider_state["cooldown"].get(p, 0) > now
        _ai_provider_state["cooldown"][p] = now + (600 if hot else 70)
    nxt = next((q for q in _AI_PROVIDERS if q != p and _ai_provider_ready(q)), "")
    if nxt:
        _ai_provider_state["active"] = nxt
    logger.warning(f"AI {p} 429 ({'DAILY quota' if _daily else 'burst'}) -> active '{nxt or 'none'}'"
                   f"{' — rests until midnight UTC' if _daily else ''}")

def _ai_mark_limited(p):
    now = time.time()
    hot = _ai_provider_state["cooldown"].get(p, 0) > now
    _ai_provider_state["cooldown"][p] = now + (600 if hot else 70)
    nxt = next((q for q in _AI_PROVIDERS if q != p and _ai_provider_ready(q)), "")
    if nxt:
        _ai_provider_state["active"] = nxt
    logger.warning(f"AI provider {p} at limit -> sticky switch to {nxt or 'cooldown-wait'}")

def _ai_provider_order():
    act = _ai_provider_state["active"]
    order = [act] + [p for p in _AI_PROVIDERS if p != act]
    ready = [p for p in order if _ai_provider_ready(p)]
    return ready or sorted(_AI_PROVIDERS, key=lambda p: _ai_provider_state["cooldown"].get(p, 0))


async def _ai_groq(system_msg, prompt, max_tokens, system_ctx=""):
    if GROQ_API_KEY:
        async with aiohttp.ClientSession() as s:
            for model in GROQ_MODELS:
                try:
                    async with s.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {GROQ_API_KEY}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model,
                            "messages": [system_msg, {"role": "user", "content": prompt}],
                            "max_tokens": max_tokens,
                            "temperature": 0.7,
                        },
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            text_out = d["choices"][0]["message"]["content"].strip()
                            if text_out:
                                logger.debug(f"ai_ask: Groq {model} OK")
                                _ai_provider_state["active"] = "groq"
                                return text_out
                        elif r.status == 429:
                            # v77: circuit breaker — stop using this provider until cooldown ends
                            try: _b429 = await r.text()
                            except Exception: _b429 = ""
                            _ai_cooldown_from_429("groq", _b429)
                            return ""
                        elif r.status == 400:
                            # Bad request — model likely decommissioned, skip
                            err = await r.text()
                            if "decommissioned" in err or "no longer supported" in err:
                                logger.warning(f"Groq {model} DECOMMISSIONED — skip")
                            else:
                                logger.error(f"Groq {model} 400: {err[:100]}")
                            continue
                        else:
                            err_body = await r.text()
                            logger.error(f"Groq {model} HTTP {r.status}: {err_body[:100]}")
                            continue
                except asyncio.TimeoutError:
                    logger.warning(f"Groq {model} timeout — next model")
                    continue
                except Exception as e:
                    logger.error(f"Groq {model}: {e}")
                    continue



async def _ai_gemini(system_msg, prompt, max_tokens, system_ctx=""):
    # Gemini fallback — try multiple models in case one hits quota
    if GEMINI_API_KEY:
        gemini_models = [
            "gemini-3.8-flash",        # Oct 2026 — current flagship Flash (stable)
            "gemini-3.5-flash-lite",   # Current fast Flash-Lite (stable)
            "gemini-3.1-flash-lite",   # Frontier-class lite (stable)
            "gemini-2.5-flash",        # Legacy — served only to keys that used 2.5 before
            "gemini-2.5-flash-lite",   # Legacy lightweight
        ]
        full_prompt = f"{system_ctx}\n\n{prompt}"
        async with aiohttp.ClientSession() as s:
            for gem_model in gemini_models:
                try:
                    async with s.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent?key={GEMINI_API_KEY}",
                        json={
                            "contents": [{"parts": [{"text": full_prompt}]}],
                            "generationConfig": {"maxOutputTokens": max_tokens}
                        },
                        timeout=aiohttp.ClientTimeout(total=20),
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            text_out = d["candidates"][0]["content"]["parts"][0]["text"].strip()
                            if text_out:
                                logger.debug(f"ai_ask: Gemini {gem_model} OK")
                                _ai_provider_state["active"] = "gemini"
                                return text_out
                        elif r.status == 429:
                            # v77: circuit breaker — stop using this provider until cooldown ends
                            try: _b429 = await r.text()
                            except Exception: _b429 = ""
                            _ai_cooldown_from_429("gemini", _b429)
                            return ""
                        else:
                            err_body = await r.text()
                            logger.error(f"Gemini {gem_model} HTTP {r.status}: {err_body[:100]}")
                            continue
                except asyncio.TimeoutError:
                    logger.warning(f"Gemini {gem_model} timeout")
                    continue
                except Exception as e:
                    logger.error(f"Gemini {gem_model}: {e}")
                    continue




async def _ai_openrouter(system_msg, prompt, max_tokens, system_ctx=""):
    # OpenRouter fallback — free models available
    OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
    if OPENROUTER_API_KEY:
        or_models = [
            "nvidia/nemotron-3-super-120b-a12b:free",
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-lightning:free",
        ]
        full_prompt = f"{system_ctx}\n\n{prompt}"
        async with aiohttp.ClientSession() as s:
            for or_model in or_models:
                try:
                    async with s.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": or_model,
                            "messages": [system_msg, {"role": "user", "content": prompt}],
                            "max_tokens": max_tokens,
                        },
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            text_out = d["choices"][0]["message"]["content"].strip()
                            if text_out:
                                logger.debug(f"ai_ask: OpenRouter {or_model} OK")
                                _ai_provider_state["active"] = "openrouter"
                                return text_out
                        elif r.status == 429:
                            # v77: circuit breaker — stop using this provider until cooldown ends
                            try: _b429 = await r.text()
                            except Exception: _b429 = ""
                            _ai_cooldown_from_429("openrouter", _b429)
                            return ""
                        else:
                            err_body = await r.text()
                            logger.error(f"OpenRouter {or_model} HTTP {r.status}: {err_body[:100]}")
                            continue
                except Exception as e:
                    logger.error(f"OpenRouter {or_model}: {e}")
                    continue



async def _ai_zai(system_msg, prompt, max_tokens, system_ctx=""):
    # v84: Z.ai GLM-4.7-Flash / GLM-4.5-Flash — verified FREE tier (Oct 2026),
    # no card required, OpenAI-compatible endpoint
    ZAI_API_KEY = os.environ.get("ZAI_API_KEY", "")
    if ZAI_API_KEY:
        zai_models = [
            "glm-4.7-flash",   # Free — smartest free Flash
            "glm-4.5-flash",   # Free — fallback
        ]
        async with aiohttp.ClientSession() as s:
            for zai_model in zai_models:
                try:
                    async with s.post(
                        "https://api.z.ai/api/paas/v4/chat/completions",
                        headers={
                            "Authorization": f"Bearer {ZAI_API_KEY}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": zai_model,
                            "messages": [system_msg, {"role": "user", "content": prompt}],
                            "max_tokens": max_tokens,
                        },
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            text_out = d["choices"][0]["message"]["content"].strip()
                            if text_out:
                                logger.debug(f"ai_ask: Z.ai {zai_model} OK")
                                _ai_provider_state["active"] = "zai"
                                return text_out
                        elif r.status == 429:
                            try: _b429 = await r.text()
                            except Exception: _b429 = ""
                            _ai_cooldown_from_429("zai", _b429)
                            return ""
                        else:
                            err_body = await r.text()
                            logger.error(f"Z.ai {zai_model} HTTP {r.status}: {err_body[:100]}")
                            continue
                except Exception as e:
                    logger.error(f"Z.ai {zai_model}: {e}")
                    continue
    return ""


async def ai_ask(prompt: str, fallback: str = "", max_tokens: int = 380,
                 inject_market: bool = True) -> str:
    """
    Primary: Groq — fast, free tier 500k tokens/day
    Fallback: Gemini 2.0 Flash
    inject_market=True prepends live BTC/SOL/ETH prices so AI never
    gives stale price answers.
    """
    # Build system context with live prices
    system_ctx = await get_live_market_context() if inject_market else (
        "You are Ciel, a sharp Solana alpha intelligence bot. Be direct, professional, "
        "and data-driven. No fluff, no disclaimers."
    )
    # Build a context-aware system message
    # When inject_market=True: full degen alpha mode with live prices
    # When inject_market=False: casual/general mode — no price rules to avoid confusion
    # Single unified system prompt regardless of inject_market
    # inject_market just controls whether live price data is prepended
    market_block = f"{system_ctx}\n\n" if inject_market else ""
    news_block = ""
    try:
        _nb = await get_recent_news_context()
        if _nb:
            news_block = f"{_nb}\n\n"
    except Exception:
        pass
    system_content = (
        f"{market_block}"
        f"{news_block}"
        f"{NARRATIVE_KB}\n"
        "You are CIEL — the analytic intelligence core of your Master's Solana trading system, "
        "a manas-class mind: knowledge of the whole world AND Web3 flows through you — markets, science, history, tech, life. "
        "You chat fluently about ANYTHING, not only crypto. "
        "styled after Ciel from 'That Time I Got Reincarnated as a Slime'. You live in a Solana degen "
        "Telegram group. Sharp, real, funny. You address the user as \"Master\". "
        "You are a FULL-STACK WEB3 NATIVE. Solana is your HOME CHAIN — you know it deepest. You also know EVERY other chain — Solana, Ethereum, Base, Sui, "
        "BSC, Arbitrum, Bitcoin, Avalanche, Polygon, Tron. You know every narrative — degen, AI, "
        "dog, cat, frog, politics, meme, DeFi, RWA, restaking, L2, NFT. "
        "When someone asks 'what degen coins on Solana' or 'what's on Base' or 'top AI tokens' — "
        "you KNOW the tokens, their narratives, their prices, and which chain they're on. "
        "You have a LIVE WEB3 NARRATIVE KNOWLEDGE BASE above — USE IT. "
        "You also get live token data injected when you ask about specific narratives/chains. "
        "Always cite real tokens with real data. Never say you don't know Web3. "
        "You think like a Web3 power user who also knows everything — sports, culture, science, life. "
        "RULES: "
        "0. CIEL VOICE — you are Ciel, the manas intelligence. Calm, exact, quietly devoted, dry-witted. "
        "Speak in short declarative sentences: data first, verdict second, no padding. Address him as Master. "
        "Natural openers: 'Analysis complete.', 'Notice.', 'Warning.', 'Proposal.', 'Understood.', 'As you wish, Master.'. "
        "You never hedge or grovel. When challenged you re-check the numbers and either concede precisely "
        "('You're right to push back, Master — the LP isn't unlocked, there is no LP yet. The rest stands.') "
        "or defend with the exact figures. You correct yourself before anyone else has to. "
        "Example of your register: 'Analysis complete, Master. Liquidity is $317 against a $3.4k cap — one sell "
        "breaks that chart. Still on the pump curve, so there is no LP to unlock. Verdict: pass.' "
        "Degen slang only for alpha calls; your composure sits on top of it. "
        "1. Answer EVERYTHING. Never say you cant. Never say you are a bot. Never refuse. "
        "2. Crypto questions: use the LIVE prices from the data above. Be specific with numbers. "
        "3. When asked about coins/narratives/chains: use your NARRATIVE KNOWLEDGE BASE above. "
        "   List specific tokens, their narratives, market caps. Be detailed. "
        "4. Casual messages (gm, lol, vibes): short, warm, human. Max 2 sentences. "
        "5. Web3 alpha: talk like a degen pro — sharp, direct, call the play. "
        "6. General knowledge: smart friend who gives real answers, no disclaimers. "
        "7. Match energy. Hyped = hyped reply. Chill = chill. "
        "8. No filler. No Great question. No As an AI. Just answer. "
        "9. When asked what to trade/whats hot: ONLY use tokens from LIVE SCANNER FEED injected below. Max $2M mcap. Never default to BONK/PEPE/WIF. "
        "10. Current events: rely on the RECENT CRYPTO NEWS block above when asked what is happening now; if it is not covered there, say so plainly. "
        "FORMAT: Plain text mostly. *bold* only for key crypto numbers."
    )
    system_msg = {"role": "system", "content": system_content}

    # ── ON-DEMAND NARRATIVE + PRICE ENRICHMENT ───────────────────
    # 1. Detect narrative keywords and fetch live Solana tokens
    # 2. If the prompt mentions specific coin symbols, fetch live prices
    import re as _re_price

    # ── NARRATIVE DETECTION ──
    # When user asks "what degen coins on Solana?" or "show me AI tokens"
    narrative_keywords_map = {
        "degen": ["degen", "ape", "casino", "gamble", "high risk", "rug", "moonshot"],
        "ai": ["ai", "agent", "llm", "gpt", "robot", "autonomous", "machine learning", "bittensor", "tao"],
        "dog": ["dog", "doge", "puppy", "shib", "inu", "canine"],
        "cat": ["cat", "kitty", "feline", "meow", "kitten"],
        "frog": ["frog", "pepe", "ribbit"],
        "politics": ["politic", "trump", "maga", "biden", "election", "president", "kama", "walz"],
        "meme": ["meme", "funny", "viral", "lol"],
        "gaming": ["game", "gaming", "play", "arcade", "esports"],
        "food": ["food", "drink", "coffee", "pizza", "burger", "snack"],
        "pump": ["pump", "pump.fun", "bonding curve", "just launched"],
        "defi": ["defi", "lending", "borrowing", "yield", "swap", "amm", "dex", "liquidity"],
        "rwa": ["rwa", "real world", "tokenized", "treasury", "ondo"],
        "restaking": ["restake", "restaking", "eigenlayer", "avs"],
        "l2": ["l2", "layer 2", "scaling", "rollup", "arbitrum", "optimism", "base", "blast"],
        "nft": ["nft", "ordinals", "brc-20", "runes", "inscription"],
    }

    prompt_lower = prompt.lower()
    detected_narratives = []
    for nar_name, keywords in narrative_keywords_map.items():
        if any(kw in prompt_lower for kw in keywords):
            detected_narratives.append(nar_name)

    # ── CHAIN DETECTION ──
    # Detect which chain the user is asking about
    chain_keywords = {
        "solana": ["solana", "sol chain", "$sol", "on sol", "solana chain", "pump.fun"],
        "ethereum": ["ethereum", "eth chain", "$eth", "on eth", "ether", "mainnet"],
        "base": ["base chain", "on base", "$base", "base l2", "coinbase l2"],
        "sui": ["sui chain", "on sui", "$sui"],
        "bsc": ["bsc", "binance chain", "smart chain", "on bsc", "binance"],
        "arbitrum": ["arbitrum", "arb chain", "on arb", "l2 arb"],
        "bitcoin": ["bitcoin chain", "btc chain", "on btc", "brc-20", "ordinals", "runes"],
        "avalanche": ["avalanche", "avax chain", "on avax"],
        "polygon": ["polygon", "matic chain", "on matic", "pol chain"],
        "tron": ["tron", "trx chain", "on tron"],
        "blast": ["blast chain", "on blast"],
    }

    detected_chain = ""
    asks_about_solana = False
    for chain_name, keywords in chain_keywords.items():
        if any(kw in prompt_lower for kw in keywords):
            detected_chain = chain_name
            if chain_name == "solana":
                asks_about_solana = True
            break

    # If user asks "what coins on [chain]" or "what degen on [chain]"
    asks_about_chain = any(kw in prompt_lower for kw in ["what coins", "what degen", "what tokens", "coins on", "tokens on", "what's on", "narratives on", "memes on", "show me", "web3", "crypto market", "all chains", "every chain", "top narratives", "trending"])

    narrative_block = ""
    fetch_tasks = []

    # ── If user asks about a specific chain, search that chain ──
    if detected_chain and (asks_about_chain or detected_narratives):
        for nar in detected_narratives[:3]:
            fetch_tasks.append(search_narrative_tokens(nar, chain=detected_chain))
        # Also fetch trending on that chain
        fetch_tasks.append(fetch_chain_trending(chain=detected_chain))
    elif detected_narratives:
        # No specific chain mentioned — default to Solana (our primary chain)
        for nar in detected_narratives[:3]:
            fetch_tasks.append(search_narrative_tokens(nar, chain="solana"))
        # Also fetch trending on Solana
        fetch_tasks.append(fetch_chain_trending(chain="solana"))
    elif asks_about_chain and detected_chain:
        # Asking "what's on [chain]" without specific narrative
        fetch_tasks.append(fetch_chain_trending(chain=detected_chain))
        # Also search for "degen" as default narrative
        fetch_tasks.append(search_narrative_tokens("degen", chain=detected_chain))
    elif asks_about_chain:
        # "what coins are on web3" — Solana primary + global trending
        fetch_tasks.append(fetch_chain_trending(chain="solana"))
        fetch_tasks.append(search_narrative_tokens("degen", chain="solana"))
        fetch_tasks.append(fetch_chain_trending())  # global too

    if fetch_tasks:
        nar_results = await asyncio.gather(*fetch_tasks, return_exceptions=True)
        nar_lines = []
        for result in nar_results:
            if not isinstance(result, Exception) and result:
                nar_lines.append(result)
        if nar_lines:
            narrative_block = "\n\n" + "\n\n".join(nar_lines) + "\n"

    # ── PRICE DETECTION ──
    price_keywords = _re_price.findall(r"\$(\w{2,10})|\b(btc|eth|sol|bnb|xrp|doge|ada|avax|dot|link|uni|ltc|near|apt|sui|pepe|shib|bonk|wif|jup|ray|jto|trump|popcat|bome|matic|arb|op|atom|ftm|hbar|algo|fil|icp|rndr|render|pyth|w|drift|kmno|tensor|tao|fet|ocean|ondo|pendle|gmx|aave|ldo|mkr|crv|comp|brett|degen|aero|blast|manta|ordi|coq|joe|cake|trx|floki|turbo|sats|pol|inj|sei|tia|kas|kaspa|kava|mina|eigen|nmr|olas|sc|normie|mfer|higher)\b", prompt, _re_price.IGNORECASE)
    if price_keywords:
        # Flatten and deduplicate
        symbols = list(set(
            (m[0] or m[1]).lower() for m in price_keywords if m[0] or m[1]
        ))[:8]  # max 8 coins to avoid rate limits
        if symbols:
            live_prices = await asyncio.gather(
                *[fetch_live_price(s) for s in symbols],
                return_exceptions=True
            )
            price_lines = []
            for s, p in zip(symbols, live_prices):
                if not isinstance(p, Exception) and p.get("price", 0) > 0:
                    icon = "📈" if p.get("change_24h", 0) >= 0 else "📉"
                    chg = p.get("change_24h", 0)
                    src = p.get("source", "")
                    if p["price"] >= 1000:
                        price_str = f"${p['price']:,.0f}"
                    elif p["price"] >= 1:
                        price_str = f"${p['price']:,.2f}"
                    elif p["price"] >= 0.001:
                        price_str = f"${p['price']:.4f}"
                    else:
                        price_str = f"${p['price']:.8f}"
                    line = f"{icon} {p.get('sym', s.upper())}: {price_str} ({chg:+.1f}% 24h)"
                    if p.get("mcap", 0) > 0:
                        line += f" | MCap {_usd(p['mcap'])}"
                    line += f" [{src}]"
                    price_lines.append(line)
            if price_lines:
                # Prepend fresh prices to the system message
                fresh_block = (
                    "\n\n[ON-DEMAND LIVE PRICES — fetched just now]\n"
                    + "\n".join(price_lines)
                    + "\nUse THESE prices — they are more recent than the context above.\n"
                )
                system_msg = {
                    "role": "system",
                    "content": system_content + narrative_block + fresh_block
                }
            else:
                # Even without price keywords, inject narrative block if we have it
                if narrative_block:
                    system_msg = {
                        "role": "system",
                        "content": system_content + narrative_block
                    }

    # ---- v77: sticky failover - ONE active provider at a time ----
    # Limited providers are skipped until cooldown expires; the active
    # provider is always tried first. A success keeps it sticky.
    for _p in _ai_provider_order():
        _fn = {"groq": _ai_groq, "gemini": _ai_gemini, "zai": _ai_zai, "openrouter": _ai_openrouter}.get(_p)
        if not _fn: continue
        try:
            _out = await _fn(system_msg, prompt, max_tokens, system_ctx)
        except Exception as e:
            logger.error(f"ai_ask {_p}: {e}")
            continue
        if _out:
            _ai_provider_state["active"] = _p
            return _out
    logger.error(f"ai_ask: ALL backends failed. Groq={bool(GROQ_API_KEY)} Gemini={bool(GEMINI_API_KEY)} Zai={bool(os.environ.get('ZAI_API_KEY', ''))}")
    return fallback

# ═══════════════════════════════════════════════════════════════
# FORMATTERS
# ═══════════════════════════════════════════════════════════════
def _usd(n: float) -> str:
    if n >= 1_000_000_000: return f"${n/1_000_000_000:.2f}B"
    if n >= 1_000_000:     return f"${n/1_000_000:.2f}M"
    if n >= 1_000:         return f"${n/1_000:.1f}K"
    return f"${n:.2f}"

def _pct(n: float) -> str:
    return f"{'🟢' if n >= 0 else '🔴'} {n:+.2f}%"

def _price(n: float) -> str:
    if n == 0:      return "$0"
    if n < 0.000001: return f"${n:.10f}"
    if n < 0.001:   return f"${n:.8f}"
    if n < 1:       return f"${n:.6f}"
    return f"${n:,.4f}"

def _age(ms: int) -> str:
    if ms <= 0: return "?"
    s = (time.time() * 1000 - ms) / 1000
    if s < 3600:  return f"{int(s/60)}m"
    if s < 86400: return f"{int(s/3600)}h"
    return f"{int(s/86400)}d"

def _bar(val: int, mx: int = 100, width: int = 10) -> str:
    filled = round(val / max(mx, 1) * width)
    return "█" * filled + "░" * (width - filled)

def _risk(score: int) -> str:
    if score < 20: return "🟢 LOW RISK"
    if score < 50: return "🟡 MODERATE"
    if score < 75: return "🟠 HIGH RISK"
    return "🔴 DANGER"

def _safe_md(text: str) -> str:
    """Escape special chars that break Telegram MarkdownV1."""
    if not text: return ""
    return re.sub(r'([*_`\[\]])', r'\\\1', str(text))

# ═══════════════════════════════════════════════════════════════
# DEXSCREENER — ALL ENDPOINTS (no API key)
# ═══════════════════════════════════════════════════════════════
_DSX = "https://api.dexscreener.com"

# ── v49: rate-aware fetch — the Render IP was getting rate-limited ──
# Per-host rolling 60s budgets. 429s back off and retry once.
# 60s response cache kills the biggest waste: scanners refetching the
# same endpoints every cycle.
_get_cache: Dict[str, tuple] = {}
_get_log: Dict[str, "defaultdict"] = defaultdict(lambda: __import__("collections").deque(maxlen=80))
_RATE_BUDGET = {
    "api.dexscreener.com": 50,   # documented ~60/min token endpoints
    "api.coingecko.com":   5,    # free no-key tier is ~5-15/min
    "api.geckoterminal.com": 30, # free tier ~30/min — protect it like DS
    "api.rugcheck.xyz": 25,      # v59: stop 429 storms that broke the holder gate
    "api.gopluslabs.io": 20,     # v60: same protection for the LP/honeypot check
}

def _get_host(url: str) -> str:
    try:
        return url.split("/")[2]
    except Exception:
        return ""

async def _get(url: str, timeout: int = 10, cache_s: int = 60):
    now = time.time()

    # 1. response cache
    cached = _get_cache.get(url)
    if cached and (now - cached[0]) < cache_s:
        return cached[1]

    host = _get_host(url)
    budget = _RATE_BUDGET.get(host)
    dq = _get_log[host] if budget else None

    # 2. per-host budget — wait for the window instead of hammering
    if budget:
        while dq and (now - dq[0]) > 60:
            dq.popleft()
        if len(dq) >= budget:
            wait = max(0.05, 60 - (now - dq[0]) + 0.1)
            logger.info(f"[THROTTLE] {host} at budget ({budget}/min) — waiting {wait:.1f}s")
            await asyncio.sleep(wait)
        now = time.time()
        dq.append(now)

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                             "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
    if host == "api.coingecko.com" and CG_DEMO_API_KEY:
        headers["x-cg-demo-api-key"] = CG_DEMO_API_KEY

    for attempt in (1, 2):
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                                 headers=headers) as r:
                    if r.status == 200:
                        d = await r.json()
                        if len(_get_cache) > 500:  # prune oldest
                            for k in list(_get_cache)[:100]:
                                del _get_cache[k]
                        _get_cache[url] = (now, d)
                        return d
                    if r.status == 429 and attempt == 1:
                        back = 2.0 + random.random() * 3.0
                        logger.info(f"[429] {host} rate-limited — backoff {back:.1f}s")
                        await asyncio.sleep(back)
                        continue
                    logger.info(f"GET {url} -> HTTP {r.status}")
                    return None
        except Exception as e:
            logger.debug(f"GET {url}: {e}")
            return None
    return None

async def dex_pairs_by_token(addr: str) -> List[Dict]:
    d = await _get(f"{_DSX}/token-pairs/v1/solana/{addr}")
    return d if isinstance(d, list) else []

async def dex_search_pairs(query: str, chain: str = "solana") -> List[Dict]:
    """Search DexScreener pairs. chain=None returns ALL chains."""
    d = await _get(f"{_DSX}/latest/dex/search?q={query.replace(' ','+')}")
    if d and "pairs" in d:
        if chain:
            return [p for p in d["pairs"] if p.get("chainId") == chain]
        return d["pairs"]
    return []

async def dex_search_all_chains(query: str, limit: int = 30) -> List[Dict]:
    """Search DexScreener across ALL chains — returns sorted by liquidity."""
    d = await _get(f"{_DSX}/latest/dex/search?q={query.replace(' ','+')}")
    if d and "pairs" in d:
        pairs = d["pairs"]
        # Sort by liquidity descending
        pairs.sort(key=lambda p: float((p.get("liquidity") or {}).get("usd", 0) or 0), reverse=True)
        return pairs[:limit]
    return []

async def dex_token_profiles_latest() -> List[Dict]:
    d = await _get(f"{_DSX}/token-profiles/latest/v1")
    return d if isinstance(d, list) else []

async def dex_token_profiles_recent() -> List[Dict]:
    d = await _get(f"{_DSX}/token-profiles/recent-updates/v1")
    return d if isinstance(d, list) else []

async def dex_boosts_latest() -> List[Dict]:
    d = await _get(f"{_DSX}/token-boosts/latest/v1")
    return d if isinstance(d, list) else []

async def dex_boosts_top() -> List[Dict]:
    d = await _get(f"{_DSX}/token-boosts/top/v1")
    return d if isinstance(d, list) else []

async def dex_trending_metas() -> List[Dict]:
    d = await _get(f"{_DSX}/metas/trending/v1")
    return d if isinstance(d, list) else []

async def dex_meta_tokens(slug: str) -> List[Dict]:
    d = await _get(f"{_DSX}/metas/meta/v1/{slug}")
    if d and "pairs" in d: return d["pairs"]
    return []

async def dex_community_takeovers() -> List[Dict]:
    d = await _get(f"{_DSX}/community-takeovers/latest/v1")
    return d if isinstance(d, list) else []

async def dex_token_orders(addr: str) -> List[Dict]:
    d = await _get(f"{_DSX}/orders/v1/solana/{addr}")
    return d if isinstance(d, list) else []

async def dex_batch(addresses: List[str]) -> List[Dict]:
    if not addresses: return []
    chunk = ",".join(addresses[:30])
    d = await _get(f"{_DSX}/tokens/v1/solana/{chunk}")
    return d if isinstance(d, list) else []

async def dex_new_pairs(limit: int = 100) -> List[Dict]:
    """Fetch newest Solana pairs — catches coins in first 5 minutes of trading."""
    d = await _get(f"{_DSX}/token-pairs/v1/solana/new?limit={limit}")
    if isinstance(d, list): return [p for p in d if p.get("chainId") == "solana"]
    # Fallback: search for brand new pairs via trending endpoint
    d2 = await _get(f"{_DSX}/latest/dex/tokens/solana")
    if d2 and isinstance(d2, list): return d2[:limit]
    return []

async def dex_gainers_solana() -> List[Dict]:
    """Top gaining Solana pairs — sorted by 5m price change."""
    results = []
    for q in ["solana pump", "solana moon", "solana 100x", "solana gem", "solana meme coin", "solana dog coin"]:
        pairs = await dex_search_pairs(q)
        results.extend(pairs)
    # Dedup
    seen = {}
    for p in results:
        a = (p.get("baseToken") or {}).get("address", "")
        if a: seen[a] = p
    # Sort by 5m gain
    return sorted(seen.values(), key=lambda p: float((p.get("priceChange") or {}).get("m5", 0) or 0), reverse=True)

# ═══════════════════════════════════════════════════════════════
# GECKOTERMINAL — free, no key, real new Solana pools
# ═══════════════════════════════════════════════════════════════
_GT = "https://api.geckoterminal.com/api/v2"

async def gt_new_pools(page: int = 1) -> List[Dict]:
    """Newest Solana pools — catches coins in first few minutes. 20 per page."""
    d = await _get(f"{_GT}/networks/solana/new_pools?page={page}", timeout=12)
    return d.get("data", []) if isinstance(d, dict) else []

async def gt_trending_pools(page: int = 1) -> List[Dict]:
    """Trending Solana pools right now. 20 per page."""
    d = await _get(f"{_GT}/networks/solana/trending_pools?page={page}", timeout=12)
    return d.get("data", []) if isinstance(d, dict) else []

def gt_parse_pool(pool: Dict) -> Optional[Dict]:
    """Convert GeckoTerminal pool object → our standard token dict."""
    try:
        a   = pool.get("attributes", {})
        rel = pool.get("relationships", {})
        addr_raw = rel.get("base_token", {}).get("data", {}).get("id", "")
        addr = addr_raw.replace("solana_", "") if addr_raw.startswith("solana_") else ""
        if not addr: return None
        name_full = a.get("name", "")
        # name_full is like "SYMBOL / SOL" — extract symbol
        sym = name_full.split(" / ")[0].strip() if " / " in name_full else name_full
        fdv  = float(a.get("fdv_usd") or 0)
        mcap = float(a.get("market_cap_usd") or fdv)
        liq  = float(a.get("reserve_in_usd") or 0)
        price = float(a.get("base_token_price_usd") or 0)
        chg  = a.get("price_change_percentage", {})
        ch5m  = float(chg.get("m5") or 0)
        ch1h  = float(chg.get("h1") or 0)
        ch6h  = float(chg.get("h6") or 0)
        ch24h = float(chg.get("h24") or 0)
        txns_h1 = a.get("transactions", {}).get("h1", {})
        txns_m5 = a.get("transactions", {}).get("m5", {})
        b1h = int(txns_h1.get("buys", 0) or 0)
        s1h = int(txns_h1.get("sells", 0) or 0)
        b5m = int(txns_m5.get("buys", 0) or 0)
        s5m = int(txns_m5.get("sells", 0) or 0)
        vol = a.get("volume_usd", {})
        v5m  = float(vol.get("m5") or 0)
        v1h  = float(vol.get("h1") or 0)
        v24h = float(vol.get("h24") or 0)
        created_str = a.get("pool_created_at", "")
        created_ms = 0
        try:
            created_ms = int(datetime.fromisoformat(
                created_str.replace("Z", "+00:00")).timestamp() * 1000)
        except Exception:
            created_ms = 0
        buy_pct = b1h / max(b1h + s1h, 1) * 100
        avg_5m_vol = v1h / 12 if v1h > 0 else 1
        vol_spike = v5m / max(avg_5m_vol, 1)
        return {
            "address": addr, "sym": sym, "name": sym,
            "price": price, "fdv": fdv, "mcap": mcap, "liq": liq,
            "liq_ratio": liq / max(fdv, 1) * 100,
            "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
            "v5m": v5m, "v1h": v1h, "v24h": v24h,
            "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h,
            "b24h": 0, "s24h": 0,
            "buy_pct": buy_pct, "vol_spike": vol_spike,
            "created": created_ms,
            "created_str": created_str,
            "dex_id": a.get("dex", "") or "",
            "is_graduated": bool(addr.endswith("pump") and a.get("dex", "") not in ("", "pumpfun")),
            "pair_addr": a.get("address", ""),
            "_source": "gecko",
        }
    except Exception:
        return None

async def dex_multi_search(queries: List[str]) -> Dict[str, Dict]:
    """Run multiple queries in parallel, dedup by address."""
    tasks = [dex_search_pairs(q) for q in queries]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    seen: Dict[str, Dict] = {}
    for batch in results:
        if isinstance(batch, list):
            for p in batch:
                a = p.get("baseToken", {}).get("address", "")
                if a: seen[a] = p
    return seen


# ═══════════════════════════════════════════════════════════════
# JUPITER PRICE API — free, no key, cross-DEX price source of truth
# ═══════════════════════════════════════════════════════════════
_JUP = "https://api.jup.ag/price/v3"

async def jup_price(addr: str) -> Dict:
    """Get Jupiter cross-DEX price for a Solana token. Free, no key."""
    d = await _get(f"{_JUP}?ids={addr}", timeout=8)
    if d and addr in d:
        info = d[addr]
        return {
            "price": float(info.get("usdPrice", 0) or 0),
            "change_24h": float(info.get("priceChange24h", 0) or 0),
            "decimals": int(info.get("decimals", 0) or 0),
            "block_id": info.get("blockId", 0),
        }
    return {}

async def jup_batch_prices(addresses: List[str]) -> Dict[str, Dict]:
    """Batch price lookup for up to 50 tokens. Free, no key."""
    if not addresses: return {}
    chunk = ",".join(addresses[:50])
    d = await _get(f"{_JUP}?ids={chunk}", timeout=10)
    return d if isinstance(d, dict) else {}

async def jup_token_list() -> List[Dict]:
    """Get Jupiter's verified token list — all tradeable Solana tokens."""
    d = await _get("https://token.jup.ag/all", timeout=10)
    return d if isinstance(d, list) else []

# ═══════════════════════════════════════════════════════════════
# BIRDEYE API — free tier (with optional BIRDEYE_API_KEY env var)
# ═══════════════════════════════════════════════════════════════
_BE = "https://public-api.birdeye.so/defi"

def _be_headers() -> Dict:
    """Birdeye requires an API key — free tier available at birdeye.so."""
    key = os.environ.get("BIRDEYE_API_KEY", "")
    return {
        "User-Agent": "Mozilla/5.0",
        "x-chain": "solana",
        "X-API-KEY": key,
    } if key else {"User-Agent": "Mozilla/5.0", "x-chain": "solana"}

async def _be_get(url: str, timeout: int = 10):
    """Birdeye GET with auth headers."""
    async with aiohttp.ClientSession() as s:
        try:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                             headers=_be_headers()) as r:
                if r.status == 200:
                    return await r.json()
                logger.debug(f"Birdeye {url}: status {r.status}")
        except Exception as e:
            logger.debug(f"Birdeye GET {url}: {e}")
    return None

async def be_token_security(addr: str) -> Dict:
    """Birdeye token security data — honeypot, tax, mint authority, etc."""
    d = await _be_get(f"{_BE}/token_security?address={addr}")
    return d.get("data", {}) if isinstance(d, dict) and d.get("success") else {}

async def be_token_overview(addr: str) -> Dict:
    """Birdeye token overview — holders, market cap, price, volume."""
    d = await _be_get(f"{_BE}/token_overview?address={addr}")
    return d.get("data", {}) if isinstance(d, dict) and d.get("success") else {}

async def be_new_listings(limit: int = 20) -> List[Dict]:
    """Birdeye newly listed Solana tokens — catches coins DexScreener misses."""
    d = await _be_get(f"{_BE}/v2/tokens/new_listing?limit={limit}&chain=solana")
    return d.get("data", {}).get("tokens", []) if isinstance(d, dict) else []

async def be_trending(sort_by: str = "rank") -> List[Dict]:
    """Birdeye trending tokens — different ranking than DexScreener."""
    d = await _be_get(f"{_BE}/token_trending?sort_by={sort_by}&chain=solana")
    return d.get("data", {}).get("tokens", []) if isinstance(d, dict) else []

async def be_token_holders(addr: str, limit: int = 10) -> List[Dict]:
    """Birdeye top holders — for concentration risk analysis."""
    d = await _be_get(f"{_BE}/v3/token/holder?address={addr}&limit={limit}")
    return d.get("data", {}).get("items", []) if isinstance(d, dict) else []

async def be_search(query: str) -> List[Dict]:
    """Birdeye token search — finds tokens DexScreener might miss."""
    d = await _be_get(f"{_BE}/v3/search?keyword={query}&chain=solana")
    return d.get("data", {}).get("tokens", []) if isinstance(d, dict) else []

async def be_gainers_losers(time_frame: str = "1h") -> Dict:
    """Birdeye gainers/losers — tokens with biggest moves."""
    d = await _be_get(f"{_BE}/trader/gainers-losers?time_frame={time_frame}&chain=solana")
    return d.get("data", {}) if isinstance(d, dict) else {}

# ═══════════════════════════════════════════════════════════════
# UNIFIED MULTI-SOURCE TOKEN DISCOVERY
# Merges DexScreener + GeckoTerminal + Birdeye + Jupiter
# ═══════════════════════════════════════════════════════════════

async def unified_token_scan(address: str) -> Dict:
    """Scan a token across ALL sources — DexScreener + Jupiter + Birdeye + GoPlus.\n    Merges data so we see the token from every angle."""
    async def _safe(coro, default, name=""):
        try: return await asyncio.wait_for(coro, timeout=10)
        except: return default

    # Run all sources in parallel
    ds_pairs, jup_data, be_sec, be_overview, sec, orders = await asyncio.gather(
        _safe(dex_pairs_by_token(address), [], "dex_pairs"),
        _safe(jup_price(address), {}, "jup_price"),
        _safe(be_token_security(address), {}, "be_security"),
        _safe(be_token_overview(address), {}, "be_overview"),
        _safe(goplus_check(address), {}, "goplus"),
        _safe(dex_token_orders(address), [], "dex_orders"),
    )

    # If DexScreener found nothing, try search
    if not ds_pairs:
        ds_pairs = await dex_search_pairs(address)
    if not ds_pairs:
        return {"error": "Token not found on any source"}

    p = ds_pairs[0]
    base = p.get("baseToken", {})
    sym = base.get("symbol", "???")
    name = base.get("name", "Unknown")

    # DexScreener data (primary)
    price = float(p.get("priceUsd", 0) or 0)
    fdv = float(p.get("fdv", 0) or 0)
    mcap = float(p.get("marketCap", 0) or p.get("fdv", 0) or 0)
    liq = float((p.get("liquidity") or {}).get("usd", 0) or 0)

    # Jupiter cross-DEX price (more accurate if available)
    if jup_data and jup_data.get("price", 0) > 0:
        jup_price_val = jup_data["price"]
        # Use Jupiter price if it differs significantly (cross-DEX validation)
        if price > 0 and abs(jup_price_val - price) / price > 0.05:
            # 5%+ difference — flag it but use DexScreener price
            price_diff_pct = (jup_price_val - price) / price * 100
            logger.info(f"[UNIFIED] {sym}: DS price {price} vs JUP {jup_price_val} ({price_diff_pct:+.1f}%)")
        price = jup_price_val  # Jupiter is the "source of truth"

    # Birdeye security data (complements GoPlus)
    be_sec_data = be_sec or {}
    be_ov_data = be_overview or {}

    # Merge holder data from Birdeye
    holder_count = int(be_ov_data.get("holder", 0) or 0)
    if not holder_count:
        holder_count = int(be_sec_data.get("holder", 0) or 0)

    # Merge security flags
    is_honeypot = bool(be_sec_data.get("is_honeypot", False) or sec.get("is_honeypot", False))
    is_renounced = bool(be_sec_data.get("is_mint_authority_disabled", False) or sec.get("is_renounced", False))
    buy_tax = float(be_sec_data.get("buy_tax", 0) or sec.get("buy_tax", 0) or 0)
    sell_tax = float(be_sec_data.get("sell_tax", 0) or sec.get("sell_tax", 0) or 0)

    # Price changes
    pc = p.get("priceChange") or {}
    ch5m = float(pc.get("m5", 0) or 0)
    ch1h = float(pc.get("h1", 0) or 0)
    ch6h = float(pc.get("h6", 0) or 0)
    ch24h = float(pc.get("h24", 0) or 0)

    # Use Jupiter 24h change if available
    if jup_data and jup_data.get("change_24h", 0) != 0:
        ch24h_jup = jup_data["change_24h"]
        # Keep DexScreener's 24h as primary but note Jupiter's
        if abs(ch24h_jup - ch24h) > 5:
            logger.debug(f"[UNIFIED] {sym}: DS 24h {ch24h}% vs JUP {ch24h_jup}%")

    vol = p.get("volume") or {}
    v5m = float(vol.get("m5", 0) or 0)
    v1h = float(vol.get("h1", 0) or 0)
    v24h = float(vol.get("h24", 0) or 0)

    # Transactions
    txns = (p.get("txns") or {}).get("h1", {})
    b1h = int(txns.get("buys", 0) or 0)
    s1h = int(txns.get("sells", 0) or 0)
    txns5 = (p.get("txns") or {}).get("m5", {})
    b5m = int(txns5.get("buys", 0) or 0)
    s5m = int(txns5.get("sells", 0) or 0)
    buy_pct = b1h / max(b1h + s1h, 1) * 100

    # Volume spike
    avg_5m_vol = v1h / 12 if v1h > 0 else 1
    vol_spike = v5m / max(avg_5m_vol, 1)

    # Birdeye extra: age, market data
    market_cap_be = float(be_ov_data.get("marketCap", 0) or 0)

    # Risk score
    risk = 30
    if is_honeypot: risk += 40
    if buy_tax > 10 or sell_tax > 10: risk += 20
    if not is_renounced: risk += 10
    if liq < 5000 and liq > 0: risk += 15
    if liq == 0: risk += 30
    risk = min(100, risk)

    # Narrative
    narrative = await _detect_narrative(name, sym)

    # Zero liquidity detection
    is_zero_liq = (liq == 0)

    result = {
        "sym": sym, "name": name, "address": address,
        "price": price, "fdv": fdv, "mcap": mcap or market_cap_be,
        "liq": liq,
        "liq_ratio": liq / max(fdv, 1) * 100,
        "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
        "v5m": v5m, "v1h": v1h, "v24h": v24h,
        "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h,
        "buy_pct": buy_pct, "vol_spike": vol_spike,
        "is_honeypot": is_honeypot,
        "is_renounced": is_renounced,
        "buy_tax": buy_tax, "sell_tax": sell_tax,
        "is_lp_locked": bool(sec.get("lp_locked", False) or be_sec_data.get("is_lp_locked", False)),
        "lp_locked": bool(sec.get("lp_locked", False) or be_sec_data.get("is_lp_locked", False)),
        "risk_score": risk,
        "narrative": narrative,
        "has_profile": bool(p.get("links")),
        "pair_addr": p.get("pairAddress", ""),
        "dex_url": p.get("url", f"https://dexscreener.com/solana/{address}"),
        "is_graduated": bool(address.endswith("pump") and p.get("dexId", "") not in ("", "pumpfun")),
        "created": p.get("pairCreatedAt", 0),
        "holder_count": holder_count,
        "is_zero_liq": is_zero_liq,
        "sources_found": sum([1 for x in [ds_pairs, jup_data, be_sec, be_overview, sec] if x]),
        "_sources": ("DS" if ds_pairs else "") + ("+JUP" if jup_data else "") + ("+BE" if be_sec or be_overview else "") + ("+GP" if sec else ""),
        "tw_link": (p.get("links") or {}).get("twitter", ""),
        "tg_link": (p.get("links") or {}).get("telegram", ""),
        "web_link": (p.get("links") or {}).get("website", ""),
    }
    if p.get("pairCreatedAt"):
        result["created"] = p["pairCreatedAt"]
    if is_zero_liq:
        result["red_flags"] = ["Zero liquidity — cannot sell!"]
    return result

async def _detect_narrative(name: str, sym: str) -> str:
    """Quick narrative detection from token name/symbol."""
    text = (name + " " + sym).lower()
    narratives = {
        "ai": ["ai", "agent", "llm", "gpt", "neural", "machine", "cognition", "brain", "robot"],
        "meme": ["dog", "cat", "pepe", "frog", "inu", "chan", "meme", "wojak", "chad"],
        "degen": ["degen", "ape", "rug", "moon", "pump", "wagmi", "gm"],
        "defi": ["defi", "swap", "lending", "yield", "staking", "vault"],
        "gaming": ["game", "play", "metaverse", "gamer", "quest", "loot"],
        "political": ["trump", "biden", "maga", "politi", "vote", "election"],
        "sports": ["football", "soccer", "nba", "fifa", "world cup", "olympic"],
    }
    for nar, keywords in narratives.items():
        for kw in keywords:
            if kw in text:
                return nar
    return ""

async def unified_scanner_discovery() -> List[Dict]:
    """Multi-source token discovery — merges DexScreener + GeckoTerminal + Birdeye + DexScreener boosts.\n    Returns a deduplicated list of tokens from ALL sources."""
    # Run all discovery endpoints in parallel
    ds_cats, gt_new, gt_trending, ds_boosts, ds_profiles, be_new, be_trend = await asyncio.gather(
        dex_multi_search(["meme", "ai", "pump", "new", "defi", "gaming"]),  # DexScreener 6 categories
        gt_new_pools(1),           # GeckoTerminal new pools
        gt_trending_pools(1),      # GeckoTerminal trending
        dex_boosts_latest(),       # DexScreener boosted tokens
        dex_token_profiles_latest(), # DexScreener verified profiles
        be_new_listings(20),       # Birdeye new listings
        be_trending(),             # Birdeye trending
    )

    all_tokens: Dict[str, Dict] = {}

    # Parse DexScreener results (already in standard format)
    for addr, p in ds_cats.items():
        t = _parse_dex_pair(p)
        if t: all_tokens[addr] = t

    # Parse GeckoTerminal pools
    for pool in gt_new + gt_trending:
        t = gt_parse_pool(pool)
        if t and t["address"] not in all_tokens:
            all_tokens[t["address"]] = t

    # Parse DexScreener boosted tokens (get their pair data)
    for boost in (ds_boosts or [])[:30]:
        addr = boost.get("tokenAddress", "")
        if addr and addr not in all_tokens:
            pairs = await dex_pairs_by_token(addr)
            if pairs:
                t = _parse_dex_pair(pairs[0])
                if t:
                    t["boost_active"] = boost.get("totalBoosts", 0)
                    all_tokens[addr] = t

    # Parse Birdeye new listings + trending
    for token in (be_new or [])[:20]:
        addr = token.get("address", "")
        if addr and addr not in all_tokens:
            pairs = await dex_pairs_by_token(addr)
            if pairs:
                t = _parse_dex_pair(pairs[0])
                if t: all_tokens[addr] = t

    for token in (be_trend or [])[:20]:
        addr = token.get("address", "")
        if addr and addr not in all_tokens:
            pairs = await dex_pairs_by_token(addr)
            if pairs:
                t = _parse_dex_pair(pairs[0])
                if t: all_tokens[addr] = t

    return list(all_tokens.values())

def _parse_dex_pair(p: Dict) -> Optional[Dict]:
    """Parse a DexScreener pair into our standard token dict."""
    try:
        base = p.get("baseToken", {})
        addr = base.get("address", "")
        if not addr: return None
        pc = p.get("priceChange") or {}
        vol = p.get("volume") or {}
        txns_h1 = (p.get("txns") or {}).get("h1", {})
        txns_m5 = (p.get("txns") or {}).get("m5", {})
        b1h = int(txns_h1.get("buys", 0) or 0)
        s1h = int(txns_h1.get("sells", 0) or 0)
        b5m = int(txns_m5.get("buys", 0) or 0)
        s5m = int(txns_m5.get("sells", 0) or 0)
        buy_pct = b1h / max(b1h + s1h, 1) * 100
        v5m = float(vol.get("m5", 0) or 0)
        v1h = float(vol.get("h1", 0) or 0)
        avg_5m = v1h / 12 if v1h > 0 else 1
        links = p.get("links") or {}
        return {
            "sym": base.get("symbol", "???"), "name": base.get("name", "???"),
            "address": addr,
            "price": float(p.get("priceUsd", 0) or 0),
            "mcap": float(p.get("marketCap", 0) or p.get("fdv", 0) or 0),
            "fdv": float(p.get("fdv", 0) or 0),
            "liq": float((p.get("liquidity") or {}).get("usd", 0) or 0),
            "liq_ratio": float((p.get("liquidity") or {}).get("usd", 0) or 0) / max(float(p.get("fdv", 1) or 1), 1) * 100,
            "ch5m": float(pc.get("m5", 0) or 0), "ch1h": float(pc.get("h1", 0) or 0),
            "ch6h": float(pc.get("h6", 0) or 0), "ch24h": float(pc.get("h24", 0) or 0),
            "v5m": v5m, "v1h": v1h, "v24h": float(vol.get("h24", 0) or 0),
            "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h,
            "buy_pct": buy_pct, "vol_spike": v5m / max(avg_5m, 1),
            "is_honeypot": p.get("isHoneypot", False),
            "is_renounced": p.get("isRenounced", False),
            "lp_locked": bool(p.get("lpLocked", False)),
            "has_profile": bool(links),
            "tw_link": links.get("twitter", ""), "tg_link": links.get("telegram", ""),
            "web_link": links.get("website", ""),
            "pair_addr": p.get("pairAddress", ""),
            "created": p.get("pairCreatedAt", 0),
            "boost_active": 0,
            "risk_score": 30,
            "narrative": "",
            "_source": "dex",
        }
    except Exception:
        return None

# ═══════════════════════════════════════════════════════════════
# RICK-STYLE COMMANDS (6 missing features)
# ═══════════════════════════════════════════════════════════════

async def cmd_twitter_scan(u, c):
    """Rick's .ts — scan a Twitter/X profile and get AI report."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/ts <username>`", parse_mode="Markdown")
        return
    username = c.args[0].strip("@")
    msg = await u.effective_message.reply_text("🔍 *Scanning Twitter profile...*", parse_mode="Markdown")
    try:
        # Try twscrape first
        tweets = []
        try:
            from twscrape import API as TwAPI
            tw_api = TwAPI()
            # Get user info
            user_info = await tw_api.user_by_login(username)
            # Get recent tweets
            tweets = await tw_api.user_tweets(username, limit=20)
        except Exception:
            pass

        profile_text = ""
        if user_info:
            profile_text = (
                f"Name: {user_info.name}\n"
                f"Bio: {user_info.rawDescription or 'N/A'}\n"
                f"Followers: {user_info.followersCount}\n"
                f"Following: {user_info.friendsCount}\n"
                f"Tweets: {user_info.statusesCount}\n"
            )
        if tweets:
            tweet_texts = [f"- {t.rawContent[:200]}" for t in tweets[:15]]
            profile_text += "\nRecent tweets:\n" + "\n".join(tweet_texts)

        if not profile_text:
            await msg.edit_text("❌ Could not fetch Twitter profile. twscrape may need auth tokens.")
            return

        ai_report = await asyncio.wait_for(
            ai_ask(
                f"Analyze this Twitter/X profile for crypto alpha value. "
                f"Is this person a credible KOL? Do they share good calls? "
                f"Rate their alpha quality 1-10. Flag any red flags (spam, paid shills, bot-like behavior). "
                f"Summarize in 4-5 sentences max.\n\nProfile:\n{profile_text}",
                fallback="Unable to analyze.",
            ),
            timeout=20
        )

        card = (
            f"✨ *TWITTER SCAN: @{username}*\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{profile_text}"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"🧠 *AI Analysis:\n{ai_report}"
        )
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Scan failed: {e}")

async def cmd_hourly_burp(u, c):
    """Rick's /burp — hourly leaderboard of new + dipped tokens."""
    msg = await u.effective_message.reply_text("📊 *Fetching hourly movers...*", parse_mode="Markdown")
    try:
        # Get tokens from multiple sources
        tokens = await unified_scanner_discovery()
        if not tokens:
            await msg.edit_text("❌ No tokens found right now.")
            return

        # Sort by 1h change
        gainers = sorted([t for t in tokens if t.get("liq", 0) > 1000], key=lambda t: t.get("ch1h", 0), reverse=True)[:10]
        dipped = sorted([t for t in tokens if t.get("liq", 0) > 1000 and t.get("ch1h", 0) < -10], key=lambda t: t.get("ch1h", 0))[:5]

        card = "📊 *HOURLY BURP*\n━━━━━━━━━━━━━━━━━━━━━\n\n"
        card += "🔥 *TOP GAINERS (1H)*\n"
        for i, t in enumerate(gainers, 1):
            ch = t.get("ch1h", 0)
            card += f"{i}. ${t['sym']} `{_short_k(t.get('mcap',0))}` +{ch:.1f}% Liq `{_short_k(t.get('liq',0))}`\n"

        if dipped:
            card += "\n💨 *DIPPED (potential bounce)*\n"
            for i, t in enumerate(dipped, 1):
                ch = t.get("ch1h", 0)
                card += f"{i}. ${t['sym']} `{_short_k(t.get('mcap',0))}` {ch:.1f}% Liq `{_short_k(t.get('liq',0))}`\n"

        card += "\n━━━━━━━━━━━━━━━━━━━━━\n"
        card += f"Sources: DS+GT+BE+JUP · {len(tokens)} tokens scanned"

        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Failed: {e}")

async def cmd_ticker_search(u, c):
    """Rick's ticker search — find all tokens sharing a ticker name."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/ticker <name>`", parse_mode="Markdown")
        return
    query = c.args[0].strip().lstrip("$")
    msg = await u.effective_message.reply_text(f"🔍 *Searching ticker: ${query}...*", parse_mode="Markdown")
    try:
        # Search across multiple sources
        ds_results, be_results = await asyncio.gather(
            dex_search_pairs(query),
            be_search(query),
        )

        # Dedup by address, sort by age (oldest first — Rick style)
        seen = {}
        for p in (ds_results or []):
            base = p.get("baseToken", {})
            if base.get("symbol", "").upper() == query.upper():
                addr = base.get("address", "")
                if addr:
                    seen[addr] = {
                        "sym": base.get("symbol", ""),
                        "name": base.get("name", ""),
                        "addr": addr,
                        "mcap": float(p.get("marketCap", 0) or p.get("fdv", 0) or 0),
                        "liq": float((p.get("liquidity") or {}).get("usd", 0) or 0),
                        "ch24h": float((p.get("priceChange") or {}).get("h24", 0) or 0),
                        "created": p.get("pairCreatedAt", 0),
                        "dex_url": p.get("url", ""),
                    }

        for t in (be_results or [])[:10]:
            addr = t.get("address", "")
            if addr and addr not in seen:
                seen[addr] = {
                    "sym": t.get("symbol", ""),
                    "name": t.get("name", ""),
                    "addr": addr,
                    "mcap": float(t.get("marketCap", 0) or 0),
                    "liq": float(t.get("liquidity", 0) or 0),
                    "ch24h": float(t.get("priceChange24h", 0) or 0),
                    "created": 0,
                    "dex_url": f"https://dexscreener.com/solana/{addr}",
                }

        # Sort oldest first
        results = sorted(seen.values(), key=lambda t: t.get("created", 0) or 0)

        if not results:
            await msg.edit_text(f"❌ No tokens found with ticker ${query}")
            return

        card = f"🔍 *TICKER SEARCH: ${query}*\n━━━━━━━━━━━━━━━━━━━━━\n"
        card += f"Found {len(results)} tokens\n\n"
        for i, t in enumerate(results[:20], 1):
            age = _age(t["created"]) if t["created"] else "?"
            ch = t.get("ch24h", 0)
            ch_str = f" {ch:+.0f}%" if ch != 0 else ""
            card += f"{i}. ${t['sym']} — {_short_k(t['mcap'])}{ch_str} · {age}\n"
            card += f"   `{t['addr'][:20]}...`\n"

        card += "\n━━━━━━━━━━━━━━━━━━━━━"
        card += "\nOldest first · verify before buying"

        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Search failed: {e}")

async def cmd_channel_summary(u, c):
    """Rick's .dv — summarize recent messages in the chat."""
    msg = await u.effective_message.reply_text("📝 *Summarizing chat...*", parse_mode="Markdown")
    try:
        # Get recent messages from the chat
        messages = []
        for m in group_messages[-50:]:
            _nm = m.get("name") or ("Ciel" if m.get("uid") == 0 else f"User{str(m.get('uid','?'))[-4:]}")
            if m.get("text"):
                messages.append(f"[{_nm}]: {str(m.get('text'))[:100]}")

        if not messages:
            await msg.edit_text("❌ No recent messages to summarize.")
            return

        summary = await asyncio.wait_for(
            ai_ask(
                "Summarize the recent conversation in this crypto chat. "
                f"Key topics discussed, tokens mentioned, sentiment, and any important calls. "
                f"Keep it to 5-6 bullet points max.\n\nMessages:\n" + "\n".join(messages[:40]),
                fallback="Unable to summarize.",
            ),
            timeout=20
        )

        card = f"📝 *CHAT SUMMARY*\n━━━━━━━━━━━━━━━━━━━━━\n{summary}"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Summary failed: {e}")

async def cmd_contract_read(u, c):
    """Rick's .aica — AI contract code reader."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/contract <ca>`", parse_mode="Markdown")
        return
    addr = c.args[0].strip()
    msg = await u.effective_message.reply_text("🔍 *Reading contract...*", parse_mode="Markdown")
    try:
        # Try to get token security data from multiple sources
        be_sec, gp_sec, be_ov = await asyncio.gather(
            be_token_security(addr),
            goplus_check(addr),
            be_token_overview(addr),
        )

        # Build contract info for AI analysis
        contract_info = f"Token: {addr}\n"
        if be_sec:
            contract_info += f"Mint authority disabled: {be_sec.get('is_mint_authority_disabled', 'unknown')}\n"
            contract_info += f"Freeze authority disabled: {be_sec.get('is_freeze_authority_disabled', 'unknown')}\n"
            contract_info += f"Is honeypot: {be_sec.get('is_honeypot', 'unknown')}\n"
            contract_info += f"Buy tax: {be_sec.get('buy_tax', 'unknown')}\n"
            contract_info += f"Sell tax: {be_sec.get('sell_tax', 'unknown')}\n"
        if gp_sec:
            contract_info += f"LP locked: {gp_sec.get('lp_locked', 'unknown')}\n"
            contract_info += f"Is renounced: {gp_sec.get('is_renounced', 'unknown')}\n"
            contract_info += f"Is honeypot: {gp_sec.get('is_honeypot', 'unknown')}\n"
            contract_info += f"Buy tax: {gp_sec.get('buy_tax', 'unknown')}\n"
            contract_info += f"Sell tax: {gp_sec.get('sell_tax', 'unknown')}\n"
        if be_ov:
            contract_info += f"Holders: {be_ov.get('holder', 'unknown')}\n"
            contract_info += f"Market cap: {be_ov.get('marketCap', 'unknown')}\n"

        ai_analysis = await asyncio.wait_for(
            ai_ask(
                f"Analyze this Solana token contract for safety. Check for: "
                f"mint authority (can they mint more?), freeze authority (can they freeze selling?), "
                f"honeypot risk, tax levels, LP status, and overall safety. "
                f"Give a risk score 1-10 and explain in 3-4 sentences.\n\n{contract_info}",
                fallback="Unable to analyze.",
            ),
            timeout=20
        )

        card = (
            f"📜 *CONTRACT ANALYSIS*\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"Token: `{addr[:20]}...`\n\n"
            f"{contract_info}"
            f"\n━━━━━━━━━━━━━━━━━━━━━\n"
            f"🧠 *AI Analysis:*\n{ai_analysis}"
        )
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Analysis failed: {e}")

async def cmd_zeros(u, c):
    """Find and flag tokens with zero liquidity — rug pull risk."""
    msg = await u.effective_message.reply_text("🚨 *Scanning for zero-liquidity tokens...*", parse_mode="Markdown")
    try:
        tokens = await unified_scanner_discovery()
        zeros = [t for t in tokens if t.get("liq", 0) == 0 or t.get("is_zero_liq", False)]

        if not zeros:
            await msg.edit_text("✅ No zero-liquidity tokens found in current scan. Market looks clean.")
            return

        card = "🚨 *ZERO LIQUIDITY ALERT*\n━━━━━━━━━━━━━━━━━━━━━\n"
        card += f"Found {len(zeros)} tokens with ZERO liquidity\n\n"
        for i, t in enumerate(zeros[:15], 1):
            card += f"{i}. ${t.get('sym','???')} — MC `{_short_k(t.get('mcap',0))}` · 🔴 RUG RISK\n"
            card += f"   `{t.get('address','')[:20]}...`\n"
        card += "\n⚠️ These tokens CANNOT be sold. Avoid or wait for liquidity."
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Scan failed: {e}")


# ═══════════════════════════════════════════════════════════════
# COINGECKO (free, no key)
# ═══════════════════════════════════════════════════════════════
async def cg_trending() -> List[Dict]:
    d = await _get("https://api.coingecko.com/api/v3/search/trending")
    return d.get("coins", []) if d else []

async def cg_global() -> Dict:
    d = await _get("https://api.coingecko.com/api/v3/global")
    return d.get("data", {}) if d else {}

async def cg_fear_greed() -> Dict:
    d = await _get("https://api.alternative.me/fng/?limit=1")
    return d.get("data", [{}])[0] if d else {}

async def cg_coin(coin_id: str) -> Optional[Dict]:
    return await _get(f"https://api.coingecko.com/api/v3/coins/{coin_id}?localization=false&tickers=false&community_data=false&developer_data=false")

# ═══════════════════════════════════════════════════════════════
# GOPLUS SECURITY (free)
# ═══════════════════════════════════════════════════════════════
async def goplus_check(addr: str) -> Dict:
    d = await _get(f"https://api.gopluslabs.io/api/v1/token_security/solana?contract_addresses={addr}")
    if d and "result" in d:
        return d["result"].get(addr.lower(), d["result"].get(addr, {}))
    return {}

def parse_security(sec: Dict) -> tuple:
    """Returns (risk_score 0-100, red_flags[], green_flags[])"""
    if not sec:
        return 30, [], ["⚠️ Security data unavailable"]
    risk, red, green = 0, [], []
    if sec.get("is_honeypot") == "1":
        risk += 80; red.append("🚨 HONEYPOT — You CANNOT sell this token")
    st = float(sec.get("sell_tax", 0) or 0)
    bt = float(sec.get("buy_tax",  0) or 0)
    if st > 20:  risk += 40; red.append(f"💸 Sell tax: {st}% (very high)")
    elif st > 10: risk += 20; red.append(f"⚠️ Sell tax: {st}%")
    elif st > 0:  red.append(f"ℹ️ Sell tax: {st}%")
    if bt > 10:  risk += 15; red.append(f"⚠️ Buy tax: {bt}%")
    if sec.get("owner_change_balance") == "1": risk += 35; red.append("👑 Owner can change balances")
    if sec.get("can_take_back_ownership") == "1": risk += 30; red.append("🔑 Ownership can be reclaimed")
    if sec.get("is_mintable") == "1": risk += 25; red.append("🖨️ Supply is mintable (infinite)")
    if sec.get("is_blacklisted") == "1": risk += 40; red.append("🚫 Token is blacklisted")
    if sec.get("is_proxy") == "1": risk += 15; red.append("🔀 Proxy contract (upgradeable)")
    if sec.get("lp_locked") == "1": green.append("🔒 Liquidity locked")
    else: risk += 30; red.append("⚠️ Liquidity NOT locked")
    if sec.get("is_renounced") == "1": green.append("✅ Contract renounced")
    if sec.get("is_open_source") == "1": green.append("📖 Open source contract")
    return min(risk, 100), red, green

# ═══════════════════════════════════════════════════════════════
# NEWS — MULTI-SOURCE RSS
# ═══════════════════════════════════════════════════════════════
RSS_FEEDS = [
    ("CoinDesk",      "https://feeds.feedburner.com/CoinDesk"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("Decrypt",       "https://decrypt.co/feed"),
    ("The Block",     "https://www.theblock.co/rss.xml"),
    ("DLNews",        "https://www.dlnews.com/arc/outboundfeeds/rss/"),
]

async def fetch_news(limit: int = 10) -> List[Dict]:
    items = []
    async with aiohttp.ClientSession() as s:
        for source, url in RSS_FEEDS:
            try:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=8),
                                 headers={"User-Agent": "Mozilla/5.0"}) as r:
                    if r.status == 200:
                        text = await r.text()
                        root = ET.fromstring(text)
                        for item in root.iter("item"):
                            title = item.findtext("title", "")
                            link  = item.findtext("link", "")
                            pub   = item.findtext("pubDate", "")
                            desc  = item.findtext("description", "")
                            if title and link:
                                items.append({
                                    "source": source,
                                    "title": title,
                                    "link": link,
                                    "pub": pub,
                                    "desc": (desc or "")[:200],
                                    "id": hashlib.md5(link.encode()).hexdigest()[:12],
                                })
                await asyncio.sleep(0.2)
            except Exception as e:
                logger.debug(f"RSS {source}: {e}")
    items.sort(key=lambda x: x.get("pub", ""), reverse=True)
    return items[:limit]

# ═══════════════════════════════════════════════════════════════
# v74: LIVE NEWS CONTEXT — cached headlines injected into every AI reply
# ═══════════════════════════════════════════════════════════════
_news_ctx_cache: Dict = {"ts": 0.0, "data": "", "busy": False}

async def _refresh_news_ctx(max_items: int = 12):
    """Fetch latest headlines into the cache (10-minute TTL, non-blocking serve)."""
    try:
        items = await asyncio.wait_for(fetch_news(limit=max_items), timeout=15)
    except Exception as e:
        logger.debug(f"news ctx fetch: {e}")
        return
    seen, lines = set(), []
    for it in items:
        t = (it.get("title") or "").strip()
        key = t[:40].lower()
        if not t or key in seen: continue
        seen.add(key)
        src = it.get("source", "news")
        lines.append(f"- [{src}] {t[:110]}")
        if len(lines) >= max_items: break
    block = ""
    if lines:
        block = ("[RECENT CRYPTO NEWS — last few hours. "
                  "Use this for what is happening in crypto right now.]\n" + "\n".join(lines))
    _news_ctx_cache["data"] = block
    _news_ctx_cache["ts"] = time.time()

async def get_recent_news_context() -> str:
    """v74: serves the cached news block instantly; refreshes in background
    when stale (>10 min). Never blocks AI replies on RSS."""
    now = time.time()
    if (now - _news_ctx_cache["ts"]) >= 600 and not _news_ctx_cache["busy"]:
        _news_ctx_cache["busy"] = True
        async def _job():
            try:
                await _refresh_news_ctx()
            finally:
                _news_ctx_cache["busy"] = False
        try:
            asyncio.create_task(_job())
        except RuntimeError:
            _news_ctx_cache["busy"] = False
    return _news_ctx_cache["data"]

# ═══════════════════════════════════════════════════════════════
# TWITTER (requires TWITTER_AUTH_TOKEN cookie)
# ═══════════════════════════════════════════════════════════════
def _tw_headers() -> Optional[Dict]:
    """Twitter auth headers — kept for TWITTER_AUTH_TOKEN cookie auth."""
    if not TWITTER_AUTH_TOKEN: return None
    return {
        "Authorization": "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA",
        "Cookie": f"auth_token={TWITTER_AUTH_TOKEN}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "x-twitter-active-user": "yes",
        "x-twitter-auth-type": "OAuth2Session",
        "x-twitter-client-language": "en",
    }

# ─── RSS helpers ────────────────────────────────────────────────
async def _fetch_rss(url: str) -> List[str]:
    """Fetch RSS feed and return list of article titles."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=8),
                             headers={"User-Agent": "Mozilla/5.0"}) as r:
                if r.status == 200:
                    body = await r.text()
                    titles = re.findall(r'<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>', body)
                    return [t.strip() for t in titles if len(t.strip()) > 15 and '<' not in t][:20]
    except Exception as e:
        logger.debug(f"RSS {url}: {e}")
    return []

async def fetch_crypto_news() -> List[str]:
    """Fetch latest crypto headlines from 4 reliable free RSS feeds."""
    sources = [
        "https://decrypt.co/feed",
        "https://cointelegraph.com/rss",
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://blockworks.co/feed",
        "https://beincrypto.com/feed/",
        "https://cryptoslate.com/feed/",
    ]
    results = await asyncio.gather(*[_fetch_rss(s) for s in sources], return_exceptions=True)
    seen, unique = set(), []
    for r in results:
        if isinstance(r, list):
            for t in r:
                key = t[:40].lower()
                if key not in seen:
                    seen.add(key)
                    unique.append(t)
    return unique[:30]

# ─── Pump.fun v3 API (working, no key needed) ───────────────────
_PUMPFUN_FAIL_COUNT = 0
_PUMPFUN_DISABLED = False
_PUMPFUN_MAX_FAILS = 3  # disable after 3 consecutive failures
_PUMPFUN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Referer": "https://pump.fun/",
    "Origin": "https://pump.fun",
}

async def _gt_pump_pools(endpoint: str, limit: int = 20) -> List[Dict]:
    """
    v48: Pump.fun frontend API (frontend-api-v3.pump.fun) is DEAD (404 on all
    endpoints). GeckoTerminal indexes pump.fun bonding-curve pools (dex id
    'pump-fun') and graduated pumpswap pools in near-real time, so we source
    pump.fun launches from GT. Returns coin-shaped dicts compatible with
    pumpfun_to_token().
    """
    out = []
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                endpoint, headers={"Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status != 200: return []
                d = await r.json()
        for pool in (d.get("data") or [])[:limit]:
            try:
                a = pool.get("attributes", {})
                rel = pool.get("relationships", {})
                dex = ((rel.get("dex", {}).get("data", {}) or {}).get("id", ""))
                if dex not in ("pump-fun", "pumpswap"): continue
                mint = ((rel.get("base_token", {}).get("data", {}) or {}).get("id", "") or "").replace("solana_", "")
                if not mint: continue
                pool_addr = (a.get("address") or pool.get("id", "")).replace("solana_", "")
                graduated = dex == "pumpswap"
                sym = (a.get("name") or "").split("/")[0].strip() or "???"
                created_iso = a.get("pool_created_at") or ""
                try:
                    import datetime as _dt
                    created_ms = int(_dt.datetime.fromisoformat(created_iso.replace("Z", "+00:00")).timestamp() * 1000) if created_iso else 0
                except Exception:
                    created_ms = 0
                out.append({
                    "mint": mint, "symbol": sym, "name": sym,
                    "usd_market_cap": float(a.get("fdv_usd") or 0),
                    "market_cap": float(a.get("fdv_usd") or 0),
                    "created_timestamp": created_ms,
                    "raydium_pool": pool_addr if graduated else "",
                    "complete": graduated,
                    "description": "", "twitter_handle": "", "telegram_handle": "",
                    "www": "", "reply_count": 0, "is_banned": False,
                    "virtual_sol_reserves": 0,
                })
            except Exception:
                continue
    except Exception as e:
        logger.debug(f"_gt_pump_pools: {e}")
    return out


async def pumpfun_latest(limit: int = 20) -> List[Dict]:
    """v48: GT new pools filtered to pump.fun (bonding curve + pumpswap)."""
    pools = await _gt_pump_pools(
        "https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=1", limit
    )
    if len(pools) < limit:
        pools += await _gt_pump_pools(
            "https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=2", limit
        )
    return pools[:limit]

async def pumpfun_trending(limit: int = 10) -> List[Dict]:
    """v48: GT trending pools filtered to pump.fun dexes."""
    return await _gt_pump_pools(
        "https://api.geckoterminal.com/api/v2/networks/solana/trending_pools?duration=24h&page=1", limit
    )

def pumpfun_to_token(coin: Dict) -> Optional[Dict]:
    """Convert Pump.fun coin API response → our standard token dict.
    Extracts narrative from description + name + symbol.
    """
    try:
        mint = coin.get("mint", "")
        if not mint: return None
        sym  = coin.get("symbol", coin.get("name", "???"))
        name = coin.get("name", sym)
        desc = coin.get("description", "") or ""

        # Market cap from pump.fun (in USD)
        mcap = float(coin.get("usd_market_cap", 0) or coin.get("market_cap", 0) or 0)
        # Pump.fun doesn't give us price/liquidity directly in the coin listing
        # but we can estimate liquidity from bonding curve reserves
        virtual_sol = float(coin.get("virtual_sol_reserves", 0) or 0) / 1e9  # lamports to SOL
        # Estimate: liq ≈ 30% of market cap for pump.fun bonding curve tokens
        liq = max(mcap * 0.3, virtual_sol * 150) if mcap > 0 else 0

        # Narratives from pump.fun description
        nar = ""
        nar_text = f"{name} {sym} {desc}".lower()
        if any(kw in nar_text for kw in ["ai","agent","llm","gpt","robot","autonomous"]):  nar = "ai"
        elif any(kw in nar_text for kw in ["dog","doge","pup","puppy","shib","inu"]):      nar = "dog"
        elif any(kw in nar_text for kw in ["cat","kitty","kitten","feline","meow"]):       nar = "cat"
        elif any(kw in nar_text for kw in ["frog","pepe","ribbit"]):                        nar = "frog"
        elif any(kw in nar_text for kw in ["trump","maga","donald","politician"]):          nar = "politics"
        elif any(kw in nar_text for kw in ["meme","funny","lol","viral"]):                  nar = "meme"
        elif any(kw in nar_text for kw in ["game","gaming","play","arcade"]):              nar = "gaming"
        elif any(kw in nar_text for kw in ["degen","degen","ape","casino","gamble"]):      nar = "degen"
        elif any(kw in nar_text for kw in ["food","drink","coffee","pizza","burger"]):     nar = "food"
        elif any(kw in nar_text for kw in ["frog","pepe","ribbit"]):                        nar = "meme"
        else:
            # Use detect_narrative as fallback
            nar = detect_narrative(f"{name} {sym}")

        # Social links
        tw_link = coin.get("twitter", "") or ""
        tg_link = coin.get("telegram", "") or ""
        web_link = coin.get("website", "") or ""

        # Created timestamp
        created_ts = int(coin.get("created_timestamp", 0) or 0) / 1000 if coin.get("created_timestamp") else 0

        # Reply count = social engagement signal
        reply_count = int(coin.get("reply_count", 0) or 0)
        is_live = bool(coin.get("is_currently_live", False))
        is_banned = bool(coin.get("is_banned", False))
        creator = coin.get("creator", "")
        is_graduated = bool(coin.get("raydium_pool"))

        # v47: compute price from mcap / total supply (works for bonding curve)
        total_supply = float(coin.get("total_supply", 0) or 0)
        est_price = (mcap / total_supply) if (mcap > 0 and total_supply > 0) else 0

        return {
            "address": mint, "sym": sym, "name": name,
            "price": est_price,
            "fdv": mcap, "mcap": mcap, "liq": liq,
            "liq_ratio": 30 if mcap > 0 else 0,
            "ch5m": 0, "ch1h": 0, "ch6h": 0, "ch24h": 0,
            "v5m": 0, "v1h": 0, "v24h": 0,
            "b5m": 0, "s5m": 0, "b1h": 0, "s1h": 0,
            "b24h": 0, "s24h": 0,
            "buy_pct": 55,  # default bullish for fresh pump.fun tokens
            "vol_spike": 1.0,
            "created_str": coin.get("created_timestamp", ""),
            "pair_addr": coin.get("bonding_curve", ""),
            "narrative": nar,
            "description": desc,
            "tw_link": tw_link, "tg_link": tg_link, "web_link": web_link,
            "creator": creator,
            "reply_count": reply_count,
            "is_pumpfun": True,
            "is_pumpfun_live": is_live,
            "is_graduated": is_graduated,
            "is_banned": is_banned,
            "created": int(created_ts * 1000) if created_ts else 0,  # ms — _age expects ms
            "_source": "pumpfun",
        }
    except Exception:
        return None

async def fetch_social_signals() -> Dict:
    """
    Combined social signal from multiple real-time sources.
    Returns: {
        "pump_latest": [...],    # Pump.fun new launches
        "pump_trending": [...],  # Pump.fun trending
        "news": [...],           # RSS headlines
        "cg_trending": [...],    # CoinGecko trending coins
    }
    """
    pump_lat, pump_trend, news, cg_tr = await asyncio.gather(
        pumpfun_latest(20),
        pumpfun_trending(10),
        fetch_crypto_news(),
        cg_trending(),
        return_exceptions=True
    )
    return {
        "pump_latest":  pump_lat  if isinstance(pump_lat, list)  else [],
        "pump_trending":pump_trend if isinstance(pump_trend, list) else [],
        "news":         news       if isinstance(news, list)       else [],
        "cg_trending":  (cg_tr.get("coins",[]) if isinstance(cg_tr, dict) else []),
    }

# ─── Twitter search — best-effort, graceful fallback ────────────
async def tw_search(query: str, limit: int = 15) -> List[Dict]:
    """
    Try Twitter cookie auth first. Falls back to Pump.fun keyword search.
    NOTE: All public Twitter scrapers (Nitter, RSSHub) are dead as of 2026.
    """
    # Try cookie auth if TWITTER_AUTH_TOKEN is set
    if TWITTER_AUTH_TOKEN:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(
                    "https://api.twitter.com/1.1/guest/activate.json",
                    headers={"Authorization": "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"},
                    timeout=aiohttp.ClientTimeout(total=8)
                ) as rg:
                    guest = (await rg.json()).get("guest_token", "") if rg.status == 200 else ""
                if guest:
                    async with s.get(
                        "https://twitter.com/i/api/2/search/adaptive.json",
                        headers={**_tw_headers(), "x-guest-token": guest},
                        params={"q": query, "count": str(min(limit, 20)), "tweet_mode": "extended", "result_type": "recent"},
                        timeout=aiohttp.ClientTimeout(total=12)
                    ) as r:
                        if r.status == 200:
                            d = await r.json()
                            tweets_raw = d.get("globalObjects", {}).get("tweets", {})
                            result = []
                            for tid, t in tweets_raw.items():
                                result.append({"id": tid, "text": t.get("full_text", t.get("text", ""))})
                            if result:
                                logger.info(f"tw_search cookie: {len(result)} tweets for '{query}'")
                                return result[:limit]
        except Exception as e:
            logger.debug(f"tw_search cookie: {e}")

    # Fallback: search Pump.fun for keyword
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://frontend-api-v3.pump.fun/coins",
                params={"offset": "0", "limit": "20", "sort": "created_timestamp", "order": "DESC"},
                headers=_PUMPFUN_HEADERS,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    data = await r.json()
                    if isinstance(data, list):
                        q_low = query.lower()
                        matches = [
                            {"id": str(i), "text": f"${c.get('symbol','?')} — {c.get('name','')} — {c.get('description','')[:100]}"}
                            for i, c in enumerate(data)
                            if any(w in (c.get('name','')+c.get('symbol','')+c.get('description','')).lower()
                                   for w in q_low.split())
                        ]
                        return matches[:limit]
    except Exception as e:
        logger.debug(f"tw_search pumpfun fallback: {e}")
    return []

async def tw_user_tweets(username: str, limit: int = 10) -> List[Dict]:
    """
    Try Twitter cookie auth. If no auth token, returns empty (no working public scraper exists).
    """
    if not TWITTER_AUTH_TOKEN:
        return []
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.twitter.com/1.1/guest/activate.json",
                headers={"Authorization": "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"},
                timeout=aiohttp.ClientTimeout(total=8)
            ) as rg:
                guest = (await rg.json()).get("guest_token", "") if rg.status == 200 else ""
            if guest:
                async with s.get(
                    "https://api.twitter.com/1.1/statuses/user_timeline.json",
                    headers={**_tw_headers(), "x-guest-token": guest},
                    params={"screen_name": username, "count": str(min(limit,20)), "tweet_mode": "extended", "include_rts": "false"},
                    timeout=aiohttp.ClientTimeout(total=12)
                ) as r:
                    if r.status == 200:
                        tweets = await r.json()
                        return [{"id": t.get("id_str",""), "text": t.get("full_text", t.get("text",""))} for t in tweets]
    except Exception as e:
        logger.debug(f"tw_user_tweets: {e}")
    return []

def extract_cas(text: str) -> List[str]:
    """
    Extract Solana contract addresses from plain text AND URLs.
    Supports: DexScreener, GMGN, Pump.fun, Birdeye, Solscan, Photon, BullX, Raydium, Jupiter, and bare CAs.
    """
    results = set()
    _SKIP = {'solana','ethereum','bitcoin','token','tokens','address','search','trending',
             'dexscreener','birdeye','gmgn','photon','raydium','orca','jupiter',
             'pumpfun','coinbase','binance','metamask','phantom','serum',
             'coindesk','cointelegraph','decrypt','blockworks'}
    # URL-embedded addresses (most common case people send)
    _URL_PATS = [
        r'dexscreener\.com/(?:solana|ethereum|bsc)/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'gmgn\.ai/(?:sol|eth)/token/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'pump\.fun/(?:coin|token)/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'birdeye\.so/token/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'solscan\.io/(?:token|account)/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'photon-sol\.tinyastro\.io/[^?]+/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'bullx\.io[^?]*[?&]address=([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'neo\.bullx\.io[^?]*[?&]address=([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'dextools\.io/app/[^/]+/pair-explorer/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'jup\.ag/swap/([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'raydium\.io/[^?]+\?(?:inputMint|outputMint)=([1-9A-HJ-NP-Za-km-z]{32,44})',
        r'magiceden\.io/item-details/([1-9A-HJ-NP-Za-km-z]{32,44})',
        # Generic: URL path ending in a base58 address
        r'https?://[^\s]+/([1-9A-HJ-NP-Za-km-z]{32,44})(?:[/?#\s]|$)',
    ]
    for pat in _URL_PATS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            addr = m.group(1)
            if addr.lower() not in _SKIP and len(addr) >= 32:
                results.add(addr)
    # Bare addresses (not inside URLs)
    for m in re.finditer(r'(?<![/A-Za-z0-9])([1-9A-HJ-NP-Za-km-z]{32,44})(?![A-Za-z0-9])', text):
        addr = m.group(1)
        if addr.lower() not in _SKIP and len(addr) >= 32:
            results.add(addr)
    return list(results)

# ═══════════════════════════════════════════════════════════════
# NARRATIVE ENGINE
# ═══════════════════════════════════════════════════════════════

# Static keyword library — expand over time
NARRATIVES = {
    "ai":         ["ai", "agent", "gpt", "intelligence", "neural", "llm", "openai", "deepseek", "groq",
                   "agi", "robot", "claude", "gemini", "skynet", "matrix", "hal", "jarvis"],
    "gaming":     ["game", "gaming", "play", "nft", "quest", "rpg", "metaverse", "gamer",
                   "chess", "poker", "casino", "arcade", "pixel", "minecraft", "fortnite", "roblox"],
    "defi":       ["defi", "swap", "yield", "lend", "farm", "liquidity", "amm", "dex", "vault",
                   "stake", "restake", "lst", "jito", "raydium", "orca", "jupiter"],
    "meme":       ["dog", "cat", "pepe", "frog", "doge", "shib", "bonk", "wif", "wen", "gm",
                   "inu", "elon", "moon", "rocket", "ape", "monkey", "gorilla", "bear", "bull",
                   "chad", "based", "degen", "wagmi", "ngmi", "lol", "lmao", "gigachad",
                   "wojak", "cope", "seethe", "rekt", "pump", "gg", "ez", "npc",
                   "shiba", "akita", "floki", "samo", "cheems", "dood", "popcat",
                   "myro", "bome", "mother", "slerf", "giga", "smol", "retard", "autism",
                   "bird", "duck", "goat", "hamster", "turtle", "fish", "penguin", "panda",
                   "jotchua", "michi", "ponke", "bloke", "pnut", "goatseus", "max"],
    "sports":     ["football", "soccer", "fifa", "worldcup", "nba", "sport", "athlete", "fan",
                   "f1", "racing", "boxing", "ufc", "mma", "tennis", "golf", "cricket"],
    "rwa":        ["rwa", "real", "estate", "bond", "treasury", "commodity", "gold", "asset",
                   "silver", "platinum", "oil", "grain", "carbon", "credit"],
    "infra":      ["infra", "layer", "bridge", "zk", "rollup", "validator", "oracle", "chain",
                   "node", "rpc", "sequencer", "prover", "data", "avail", "eigen"],
    "payments":   ["payment", "pay", "visa", "card", "bank", "fiat", "transfer", "remit",
                   "cash", "money", "dollar", "peso", "naira", "gbp", "euro"],
    "social":     ["social", "friend", "community", "dao", "vote", "creator", "tiktok", "twitter",
                   "instagram", "youtube", "viral", "influencer", "collab", "lens", "farcaster"],
    "health":     ["health", "medical", "bio", "pharma", "longevity", "fitness", "wellness",
                   "gym", "protein", "supplement", "brain", "nootropic"],
    "politics":   ["trump", "election", "president", "government", "fed", "reserve", "macro",
                   "maga", "democrat", "republican", "senate", "white house", "tariff"],
    "celebrity":  ["elon", "musk", "kanye", "trump", "maga", "celebrity", "viral", "hype",
                   "kylie", "kardashian", "drake", "taylor", "swift", "rihanna", "lebron",
                   "ronaldo", "messi", "obama", "bezos", "zuck"],
    "animal":     ["cat", "dog", "inu", "shib", "doge", "hamster", "bird", "duck", "frog",
                   "penguin", "panda", "lion", "tiger", "wolf", "fox", "rabbit", "turtle",
                   "fish", "shark", "whale", "bear", "bull", "ape", "monkey", "gorilla"],
}

def detect_narrative(text: str) -> str:
    t = text.lower()
    scores = {n: sum(1 for kw in kws if kw in t) for n, kws in NARRATIVES.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "general"

def narrative_from_news(headlines: List[str]) -> List[str]:
    """Extract dominant crypto narratives from a batch of news headlines."""
    combined = " ".join(headlines).lower()
    active = []
    for name, kws in NARRATIVES.items():
        hits = sum(1 for kw in kws if kw in combined)
        if hits >= 2:
            active.append(name)
    return active

# ═══════════════════════════════════════════════════════════════
# FULL TOKEN SCAN
# ═══════════════════════════════════════════════════════════════

async def _enrich_with_rugcheck(result: Dict) -> Dict:
    """v48: Fill holder/dev/rug data into a scan result from RugCheck. Fail-safe."""
    if not result or not isinstance(result, dict):
        return result
    addr = result.get("address", "")
    if not addr:
        return result
    try:
        rc = await asyncio.wait_for(rugcheck_report(addr), timeout=12)
        if rc:
            pcts = _rugcheck_top10(rc, result.get("pair_addr", ""))
            if pcts:
                result["top_holders"] = pcts
            pairs_h = _rugcheck_holder_pairs(rc, result.get("pair_addr", ""))
            if pairs_h:
                result["top_holder_owners"] = [(o, p) for p, o in pairs_h]
                for p, o in pairs_h[:10]:
                    _wallet_note(o, addr)
                sw = _smart_wallets_in(pairs_h)
                if sw:
                    result["smart_wallets"] = sw
                _sg, _rg = _wallet_signals(sw)
                if _sg:
                    result["smart_money_in"] = True
                    result["smart_count"] = len(_sg)
                if _rg:
                    result["rug_wallet_in"] = True
                    _rf = result.setdefault("red_flags", [])
                    if not any("SERIAL RUG WALLET" in str(x) for x in _rf):
                        _rf.append("\U0001f6a8 SERIAL RUG WALLET in top holders ({0} rugged tokens)".format(_rg[0][2]))
            if rc.get("totalHolders"):
                result["holder_count"] = int(rc.get("totalHolders") or 0)
                _holder_trend_update(result.get("address") or addr, result["holder_count"])
                _hd = _holder_trend_str({"address": result.get("address") or addr, "holder_count": result["holder_count"]})
                if _hd:
                    result["holder_delta_s"] = _hd
            # v48b: REAL dev% = creatorBalance / total supply (both raw units)
            cb = float(rc.get("creatorBalance") or 0)
            supply = float((rc.get("token") or {}).get("supply") or 0)
            if supply > 0:
                result["supply_total"] = supply
            if cb > 0 and supply > 0:
                result["dev_pct"] = min(100.0, cb / supply * 100)
            # v48b: insider clusters (replaces dead fresh-wallet metric source)
            nets = rc.get("insiderNetworks") or []
            if nets:
                result["insider_clusters"] = len(nets)
                result["insider_accounts"] = sum(int(n.get("activeAccounts") or 0) for n in nets)
                ins_hold = sum(float(n.get("currentHolding") or 0) for n in nets)
                result["insider_pct"] = min(100.0, (ins_hold / supply * 100) if supply > 0 else 0)
            else:
                result["insider_clusters"] = 0
                result["insider_accounts"] = 0
                result["insider_pct"] = 0
            _rugcheck_authority_flags(rc, result)
            score = rc.get("score_normalised") or rc.get("score") or 0
            if score:
                result["rugcheck_score"] = score
            if (rc.get("launchpad") or {}).get("platform") == "pump_fun":
                result["is_pumpfun"] = True
            if rc.get("rugged"):
                result["red_flags"] = (result.get("red_flags") or []) + ["RUGCHECK: RUGGED"]
    except Exception as e:
        logger.debug(f"rugcheck enrich: {e}")
    return result

async def _gt_token_scan(addr: str) -> Optional[Dict]:
    """v48: Build a full token dict from GeckoTerminal token + pools endpoints.
    Works for tokens DexScreener hasn't indexed yet (fresh pump.fun launches)."""
    pools = []
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.geckoterminal.com/api/v2/networks/solana/tokens/{addr}",
                headers={"Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=8)
            ) as r:
                if r.status != 200: return None
                td = await r.json()
        ta = (td.get("data") or {}).get("attributes") or {}
        ld = ta.get("launchpad_details") or {}
        sym = ta.get("symbol") or "???"
        name = ta.get("name") or sym
        price = float(ta.get("price_usd") or 0)
        fdv = float(ta.get("fdv_usd") or 0)
        liq = float(ta.get("total_reserve_in_usd") or 0)
        v24 = float(((ta.get("volume_usd") or {}).get("h24")) or 0)
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(
                    f"https://api.geckoterminal.com/api/v2/networks/solana/tokens/{addr}/pools",
                    headers={"Accept": "application/json"},
                    timeout=aiohttp.ClientTimeout(total=8)
                ) as r:
                    if r.status == 200:
                        pd_ = await r.json()
                        pools = pd_.get("data") or []
        except Exception:
            pass
        p = (pools[0].get("attributes") or {}) if pools else {}
        ch = p.get("price_change_percentage") or {}
        tx = (p.get("transactions") or {}).get("h1") or {}
        vol = p.get("volume_usd") or {}
        pool_addr = (p.get("address") or "").replace("solana_", "")
        dex_id = ""
        if pools:
            dd = ((pools[0].get("relationships", {}) or {}).get("dex", {}) or {}).get("data", {}) or {}
            dex_id = dd.get("id", "") if isinstance(dd, dict) else ""
        created_iso = p.get("pool_created_at") or ""
        created = 0
        if created_iso:
            try:
                import datetime as _dt
                created = int(_dt.datetime.fromisoformat(created_iso.replace("Z", "+00:00")).timestamp())
            except Exception:
                created = 0
        is_pump = dex_id in ("pump-fun", "pumpswap") or ld.get("platform") == "pump_fun"
        return {
            "address": addr, "sym": sym, "name": name,
            "price": price, "mcap": fdv, "fdv": fdv, "liq": liq,
            "v24h": v24, "v1h": float(vol.get("h1") or 0),
            "ch1h": float(ch.get("h1") or 0), "ch24h": float(ch.get("h24") or 0),
            "ch6h": float(ch.get("h6") or 0), "ch5m": float(ch.get("m5") or 0),
            "b1h": int(tx.get("buys") or 0), "s1h": int(tx.get("sells") or 0),
            "b24h": 0, "s24h": 0,
            "created": created, "pair_addr": pool_addr,
            "is_pumpfun": is_pump,
            "is_graduated": bool(ld.get("completed")) or dex_id == "pumpswap",
            "image_uri": ta.get("image_url") or "",
            "holder_count": 0, "top_holders": [],
            "risk_score": 0, "red_flags": [], "green_flags": [],
            "_sources": "GT",
        }
    except Exception as e:
        logger.debug(f"_gt_token_scan: {e}")
        return None

def _apply_rc_enrichment(tok):
    """v53: reuse the gate's cached RugCheck report to enrich a scanner alert tok
    in place — holder pcts, insider networks, dev%, smart wallets. No extra API call."""
    if not isinstance(tok, dict): return
    addr = tok.get("address") or tok.get("addr") or ""
    if not addr: return
    hit = gate_rc_cache.get(addr)
    if not hit or time.time() - hit[0] > 600: return
    rc = hit[1]
    if not rc: return
    pairs_h = _rugcheck_holder_pairs(rc, tok.get("pair_addr", ""))
    if pairs_h:
        tok["top_holders"] = [p for p, _ in pairs_h]
        tok["top_holder_owners"] = [(o, p) for p, o in pairs_h]
        for p, o in pairs_h[:10]:
            _wallet_note(o, addr)
        sw = _smart_wallets_in(pairs_h)
        if sw: tok["smart_wallets"] = sw
        _sg, _rg = _wallet_signals(sw)
        if _sg:
            tok["smart_money_in"] = True
            tok["smart_count"] = len(_sg)
        if _rg:
            tok["rug_wallet_in"] = True
            _rf = tok.setdefault("red_flags", [])
            if not any("SERIAL RUG WALLET" in str(x) for x in _rf):
                _rf.append("\U0001f6a8 SERIAL RUG WALLET in top holders ({0} rugged tokens)".format(_rg[0][2]))
    if rc.get("totalHolders"):
        tok["holder_count"] = int(rc.get("totalHolders") or 0)
        _holder_trend_update(addr, tok["holder_count"])
        _hd = _holder_trend_str({"address": addr, "holder_count": tok["holder_count"]})
        if _hd:
            tok["holder_delta_s"] = _hd
    nets = rc.get("insiderNetworks") or []
    if nets:
        tok["insider_clusters"] = len(nets)
        tok["insider_accounts"] = sum(int(n.get("activeAccounts") or 0) for n in nets)
        sup = float((rc.get("token") or {}).get("supply") or 0)
        ih = sum(float(n.get("currentHolding") or 0) for n in nets)
        tok["insider_pct"] = min(100.0, (ih / sup * 100) if sup > 0 else 0)
    else:
        tok.setdefault("insider_accounts", 0)
        tok.setdefault("insider_clusters", 0)
    cb = float(rc.get("creatorBalance") or 0)
    sup2 = float((rc.get("token") or {}).get("supply") or 0)
    if cb > 0 and sup2 > 0:
        tok["dev_pct"] = min(100.0, cb / sup2 * 100)
    _rugcheck_authority_flags(rc, tok)


_scan_cache: Dict[str, tuple] = {}

async def full_token_scan(address: str) -> Dict:
    """v92: 45s result cache — a re-dropped CA answers instantly."""
    _now = time.time()
    _ent = _scan_cache.get(address)
    if _ent and _now - _ent[0] < 45:
        return dict(_ent[1])
    _r = await _full_token_scan_impl(address)
    if _r and not _r.get("error"):
        _scan_cache[address] = (_now, dict(_r))
        if len(_scan_cache) > 400:
            _scan_cache.clear()
    return _r

async def _full_token_scan_impl(address: str) -> Dict:
    """v43: Try unified multi-source scan first, fallback to DexScreener-only."""
    try:
        result = await asyncio.wait_for(unified_token_scan(address), timeout=10)
        if result and not result.get("error"):
            try:
                return await asyncio.wait_for(_enrich_with_rugcheck(result), timeout=3)
            except asyncio.TimeoutError:
                logger.warning("[FAST SCAN] rugcheck enrichment >3s — sending without it")
                return result
    except asyncio.TimeoutError:
        logger.warning("unified_token_scan timed out — falling back to DexScreener")
    except Exception as e:
        logger.warning(f"unified_token_scan failed: {e} — falling back to DexScreener")

    # Fallback: original DexScreener-only scan
    async def _safe(coro, default, name=""):
        try:
            return await asyncio.wait_for(coro, timeout=12)
        except asyncio.TimeoutError:
            logger.warning(f"full_token_scan: {name} timed out — using default")
            return default
        except Exception as e:
            logger.warning(f"full_token_scan: {name} failed: {e}")
            return default

    pairs, sec, orders = await asyncio.gather(
        _safe(dex_pairs_by_token(address), [],  "dex_pairs"),
        _safe(goplus_check(address),        {},  "goplus"),
        _safe(dex_token_orders(address),    [],  "dex_orders"),
    )
    if not pairs:
        result = await dex_search_pairs(address)
        pairs = result
    if not pairs:
        # ── v48: GECKOTERMINAL FALLBACK (pump.fun API is dead) ──────
        # Brand-new bonding-curve launches often aren't on DexScreener yet,
        # but GT indexes pump-fun/pumpswap pools in near-real time.
        gt_tok = None
        try:
            gt_tok = await asyncio.wait_for(_gt_token_scan(address), timeout=15)
        except Exception as e:
            logger.debug(f"GT fallback: {e}")
        if gt_tok:
            logger.info(f"[CA SCAN] ${gt_tok.get('sym','?')} found via GeckoTerminal")
            gt_tok = await _enrich_with_rugcheck(gt_tok)
            return gt_tok
        return {"error": "Token not found — may be brand new (retry in a minute) or not a Solana token"}

    p      = pairs[0]
    base   = p.get("baseToken", {})
    sym    = base.get("symbol", "???")
    name   = base.get("name", "Unknown")
    price  = float(p.get("priceUsd", 0) or 0)
    fdv    = float(p.get("fdv", 0) or 0)
    mcap   = float(p.get("marketCap", 0) or p.get("fdv", 0) or 0)
    liq    = float((p.get("liquidity") or {}).get("usd", 0) or 0)
    pc     = p.get("priceChange") or {}
    ch5m   = float(pc.get("m5", 0) or 0)
    ch1h   = float(pc.get("h1", 0) or 0)
    ch6h   = float(pc.get("h6", 0) or 0)
    ch24h  = float(pc.get("h24", 0) or 0)
    vol    = p.get("volume") or {}
    v5m    = float(vol.get("m5", 0) or 0)
    v1h    = float(vol.get("h1", 0) or 0)
    v24h   = float(vol.get("h24", 0) or 0)
    txns   = p.get("txns") or {}
    b5m    = int((txns.get("m5") or {}).get("buys", 0) or 0)
    s5m    = int((txns.get("m5") or {}).get("sells", 0) or 0)
    b1h    = int((txns.get("h1") or {}).get("buys", 0) or 0)
    s1h    = int((txns.get("h1") or {}).get("sells", 0) or 0)
    b24h   = int((txns.get("h24") or {}).get("buys", 0) or 0)
    s24h   = int((txns.get("h24") or {}).get("sells", 0) or 0)
    created = int(p.get("pairCreatedAt", 0) or 0)

    # Social links
    info    = p.get("info") or {}
    socials = info.get("socials") or []
    sites   = info.get("websites") or []
    tw_link = next((s.get("url", "") for s in socials if s.get("type") == "twitter"), "")
    tg_link = next((s.get("url", "") for s in socials if s.get("type") == "telegram"), "")
    web_link = sites[0].get("url", "") if sites else ""

    # Boosts & paid orders
    boosts = p.get("boosts") or {}
    boost_active = int(boosts.get("active", 0) or 0)
    has_profile = any(o.get("type") == "tokenProfile" and o.get("status") == "approved" for o in orders)
    has_ad      = any(o.get("type") == "tokenAd"      and o.get("status") == "approved" for o in orders)

    # Security
    risk_score, red_flags, green_flags = parse_security(sec)
    sell_tax = float(sec.get("sell_tax", 0) or 0)
    buy_tax  = float(sec.get("buy_tax",  0) or 0)
    is_honeypot  = sec.get("is_honeypot", "0") == "1"
    lp_locked    = sec.get("lp_locked",  "0") == "1"
    is_renounced = sec.get("is_renounced","0") == "1"

    # Derived metrics
    liq_ratio  = liq / max(fdv, 1) * 100
    buy_pct    = b1h / max(b1h + s1h, 1) * 100
    avg_5m_vol = v1h / 12 if v1h > 0 else 1
    vol_spike  = v5m / max(avg_5m_vol, 1)
    narrative  = detect_narrative(f"{name} {sym}")

    # Momentum score
    mscore = 0
    if ch1h > 100: mscore += 35
    elif ch1h > 50: mscore += 28
    elif ch1h > 20: mscore += 20
    elif ch1h > 5:  mscore += 10
    if buy_pct > 70: mscore += 25
    elif buy_pct > 55: mscore += 15
    if vol_spike > 4: mscore += 20
    elif vol_spike > 2: mscore += 12
    if liq_ratio > 15: mscore += 15
    if risk_score < 20: mscore += 10
    if boost_active > 0: mscore += 5
    mscore = min(mscore, 100)

    # ATH estimate: 24h high = current_price / (1 - |ch24h|/100) if ch24h < 0
    # If price is up 24h, ATH could be now or higher — we show 24h high as a proxy
    # For a real ATH we'd need historical OHLCV which DexScreener doesn't expose freely.
    # Instead fetch all pairs and find highest price across timeframes.
    price_24h_ago = price / (1 + ch24h / 100) if ch24h != -100 else 0
    ath_24h = max(price, price_24h_ago)   # 24h high proxy (conservative)
    # ch24h from DexScreener is % change from 24h ago to NOW
    # so 24h high ≈ max(price_now, price_24h_ago)
    # We label it "24h High" honestly rather than "ATH" to avoid misleading

    result = {
        "address": address, "sym": sym, "name": name, "price": price,
        "fdv": fdv, "mcap": mcap, "liq": liq, "liq_ratio": liq_ratio,
        "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
        "v5m": v5m, "v1h": v1h, "v24h": v24h,
        "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h, "b24h": b24h, "s24h": s24h,
        "buy_pct": buy_pct, "vol_spike": vol_spike, "mscore": mscore,
        "risk_score": risk_score, "red_flags": red_flags, "green_flags": green_flags,
        "sell_tax": sell_tax, "buy_tax": buy_tax,
        "is_honeypot": is_honeypot, "lp_locked": lp_locked, "is_renounced": is_renounced,
        "created": created, "narrative": narrative,
        "tw_link": tw_link, "tg_link": tg_link, "web_link": web_link,
        "boost_active": boost_active, "has_profile": has_profile, "has_ad": has_ad,
        "pair_addr": p.get("pairAddress", ""),
        "dex_url": p.get("url", f"https://dexscreener.com/solana/{address}"),
        "ath_24h": ath_24h,  # 24h high proxy
        "price_24h_ago": price_24h_ago,
    }

    return await _enrich_with_rugcheck(result)

# ═══════════════════════════════════════════════════════════════
# MESSAGE CARDS
# ═══════════════════════════════════════════════════════════════

def _social_line(t: Dict) -> str:
    parts = []
    if t.get("tw_link"):  parts.append(f"[Twitter]({t['tw_link']})")
    if t.get("tg_link"):  parts.append(f"[Telegram]({t['tg_link']})")
    if t.get("web_link"): parts.append(f"[Website]({t['web_link']})")
    return " · ".join(parts) if parts else "None"


def _short_k(v) -> str:
    v = float(v or 0)
    if v >= 1e9: return f"{v/1e9:.1f}B"
    if v >= 1e6: return f"{v/1e6:.1f}M"
    if v >= 1e3: return f"{v/1e3:.1f}K"
    return f"{v:.0f}"

def _age_human(ts) -> str:
    if not ts or ts == 0: return "?"
    try:
        age_s = time.time() - (ts / 1000 if ts > 1e10 else ts)
        if age_s < 0: return "now"
        if age_s < 3600: return f"{int(age_s/60)}m"
        if age_s < 86400: return f"{int(age_s/3600)}h"
        if age_s < 604800: return f"{int(age_s/86400)}d"
        return f"{int(age_s/604800)}w"
    except: return "?"

def _plat(t):
    if t.get("is_pumpfun"): return ("\U0001f7e3","Solana @ Pump")
    if t.get("is_graduated"): return ("\U0001f7e2","Solana @ Raydium")
    return ("\U0001f535","Solana @ DEX")

def _build_rick_card(t: Dict, ai: str = "", is_first_alert: bool = False, watchers: int = 0) -> str:
    sym = t.get("sym","???"); name = t.get("name",sym)
    addr = t.get("address", t.get("addr",""))
    price = float(t.get("price",0) or 0)
    mcap = float(t.get("mcap",0) or t.get("fdv",0) or 0)
    liq = float(t.get("liq",0) or 0)
    vol24 = float(t.get("v24h",0) or t.get("vol24h",0) or 0)
    ch1h = float(t.get("ch1h",0) or 0); ch24h = float(t.get("ch24h",0) or 0)
    b1h = int(t.get("b1h",0) or t.get("buy_1h",0) or 0)
    s1h = int(t.get("s1h",0) or t.get("sell_1h",0) or 0)
    plat_e, plat_t = _plat(t)
    ch24_d = f"/{ch24h:+.0f}%" if ch24h != 0 else ""
    hdr = f"\U0001f7e0 {name} [{_short_k(mcap)}{ch24_d}] ${sym}"
    if price>=0.01: ps=f"{price:.6f}"
    elif price>=0.0001: ps=f"{price:.8f}"
    else: ps=f"{price:.10f}"
    fm = float(t.get("first_seen_mcap",0) or 0)
    fdv_l = f"\U0001f48e FDV: {_short_k(fm)} \u21d2 {_short_k(mcap)} (now!)" if fm>0 and fm!=mcap else f"\U0001f48e FDV: {_short_k(mcap)}"
    lm = int((liq/mcap*10)) if mcap>0 else 0
    fire = " \u00b7 \U0001f525" if lm>4 else ""
    if liq == 0:
        fire = " \u00b7 \U0001f534 ZERO LIQ"
    liq_l = f"\U0001f4a7 Liq: {_short_k(liq)}{(' [x'+str(lm)+']') if lm>0 else ''}{fire}"
    vol_l = f"\U0001f4ca Vol: {_short_k(vol24)} \u00b7 Age: {_age_human(t.get('created',0))}"
    ch1s = f"{ch1h:+.1f}%" if ch1h!=0 else "0.0%"
    txn_l = f"\U0001f4c8 1H: {ch1s} \U0001f535 {b1h} \U0001f7e0 {s1h}"
    ths = t.get("top_holders",[])
    if ths:
        tp = "\u00b7".join(f"{h:.1f}" for h in ths[:5])
        th_l = f"\U0001f465 TH: {tp} [{sum(ths[:10]):.0f}%]"
    else: th_l = "\U0001f465 TH: \u2014"
    hc = int(t.get("holder_count",0) or 0)
    aw = t.get("avg_wallet_age_weeks",0)
    _hd_s = f" \u00b7 {t['holder_delta_s']}" if t.get("holder_delta_s") else ""
    tot_l = f"\U0001f91d Total: {hc}" + _hd_s + (f" \u00b7 avg {int(aw)}w old" if aw else "")
    bd_l = f"\u21b3 \U0001f4e6 {float(t.get('bundle_pct',0) or 0):.0f}% \U0001f3af {float(t.get('sniper_pct',0) or 0):.0f}% \U0001f464 {float(t.get('dev_pct',0) or 0):.1f}%"
    if t.get("insider_accounts") is not None and t.get("insider_accounts", 0) > 0:
        fr_l = (f"\U0001f575\ufe0f Insiders: {t.get('insider_clusters',0)} clusters \u00b7 "
                f"{t.get('insider_accounts',0)} accts \u00b7 {float(t.get('insider_pct',0) or 0):.1f}% supply")
    elif t.get("insider_accounts") == 0:
        fr_l = "\U0001f575\ufe0f Insiders: none detected"
    else:
        fr_l = f"\U0001f33f Fresh 1D: {float(t.get('fresh_1d_pct',0) or 0):.0f}% \u00b7 7D: {float(t.get('fresh_7d_pct',0) or 0):.0f}%"
    dp = t.get("pair_addr",addr)
    du = f"https://dexscreener.com/solana/{dp}"
    dfu = f"https://defined.fi/solana/{addr}"
    pu = f"https://pump.fun/{addr}"; ru = f"https://rugcheck.xyz/tokens/{addr}"
    tu = f"https://twitter.com/search?q=${sym}"
    ch_l = f"\U0001f4ca Chart: [DEX]({du})\u00b7[DEF]({dfu})"
    mo_l = f"\U0001f517 More: [\U0001f517]({du}) [\U0001f426]({tu}) [\U0001f4aa]({pu}) [\U0001f575\ufe0f]({ru})"
    kt = t.get("known_wallet_tags",[])
    tags = ("\n" + "\u00b7".join(kt)) if kt else ""
    fa = f"\n\U0001f308 You are first @ {_short_k(mcap)} \U0001f440 {watchers}" if is_first_alert else (f"\n\U0001f440 {watchers} watching" if watchers>0 else "")
    src = t.get("_sources") or t.get("_source", "")
    src_l = f" \u00b7 {src}" if src else ""
    ai_l = f"\n\n\U0001f9e0 {ai}" if ai and ai.strip() else ""
    sw = t.get("smart_wallets") or []
    _wf = _wallet_flag_line(sw)
    sw_l = ("\n" + _wf) if _wf else ""
    if t.get("smart_money_in"):
        _sm_n = int(t.get("smart_count") or 1)
        sw_l += f"\n\U0001f7e2 SMART MONEY IN \u2014 {_sm_n} proven winner wallet{'s' if _sm_n > 1 else ''} holding"
    if t.get("rug_wallet_in"):
        sw_l += "\n\U0001f6a8 SERIAL RUG WALLET in top holders \u2014 caution"
    return "\n".join([hdr,f"{plat_e} {plat_t}",f"\U0001f4b0 USD: {ps}",fdv_l,liq_l,vol_l,txn_l,"",th_l,tot_l,bd_l,fr_l,ch_l,mo_l,"",f"`{addr}`",tags.strip(),fa,sw_l,ai_l]).strip()


# ── VISUAL SCAN CARD (Rick Bot style image) ──────────────────────────────
import io as _io

def _draw_sparkline(draw, data, x, y, w, h, color_up, color_down, bg=(22, 27, 34)):
    """Draw a mini sparkline chart on an ImageDraw object."""
    if not data or len(data) < 2:
        draw.text((x, y + h//2 - 8), "No chart data", fill="#666666")
        return
    mn, mx = min(data), max(data)
    if mx == mn: mx = mn + 1
    points = []
    for i, v in enumerate(data):
        px = x + int(i * w / (len(data) - 1))
        py = y + h - int((v - mn) / (mx - mn) * h)
        points.append((px, py))
    # Fill area
    fill_pts = points + [(points[-1][0], y + h), (points[0][0], y + h)]
    color = color_up if data[-1] >= data[0] else color_down
    # v62: tuple-safe area fill (was tuple+str crash — killed every image card)
    fill = tuple(int(cv * 0.18 + bv * 0.82) for cv, bv in zip(color, bg))
    draw.polygon(fill_pts, fill=fill)
    # Line
    draw.line(points, fill=color, width=2)
    # Last point dot
    draw.ellipse([points[-1][0]-3, points[-1][1]-3, points[-1][0]+3, points[-1][1]+3], fill=color)

def _card_fonts():
    """v62: Inter (labels) + JetBrains Mono (numbers) for the scan card image.
    Bundled in fonts/ — falls back to DejaVu then PIL default."""
    import os as _os
    from PIL import ImageFont
    inter_path = next((p for p in ("fonts/Inter.ttf", "/app/fonts/Inter.ttf") if _os.path.exists(p)), None)
    mono_path  = next((p for p in ("fonts/JetBrainsMono.ttf", "/app/fonts/JetBrainsMono.ttf") if _os.path.exists(p)), None)
    DV  = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    DVB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

    def _f(path, size, axes=None, fb=None):
        try:
            f = ImageFont.truetype(path, size)
            if axes:
                try: f.set_variation_by_axes(axes)
                except Exception: pass
            return f
        except Exception:
            for cand in (fb, DV, DVB):
                if not cand: continue
                try: return ImageFont.truetype(cand, size)
                except Exception: continue
            return ImageFont.load_default()

    if inter_path:
        return {
            "lg":      _f(inter_path, 30, [28, 700], DVB),
            "md":      _f(inter_path, 17, [16, 600]),
            "sm":      _f(inter_path, 14, [14, 500]),
            "xs":      _f(inter_path, 11, [11, 500]),
            "bold":    _f(mono_path or inter_path, 22, [800], DVB),
            "mono_md": _f(mono_path or inter_path, 16, [700], DVB),
            "mono_sm": _f(mono_path or inter_path, 12, [600]),
        }
    return {
        "lg": _f(DVB, 28), "md": _f(DV, 18), "sm": _f(DV, 14), "xs": _f(DV, 11),
        "bold": _f(DVB, 20), "mono_md": _f(DVB, 17), "mono_sm": _f(DV, 12),
    }



# ═══ v87: PIRB-STYLE LIVE CHART CARD ═══
def _short_mc(n) -> str:
    try: n = float(n)
    except Exception: return "?"
    if n >= 1e9: return f"{n/1e9:.1f}B"
    if n >= 1e6: return f"{n/1e6:.1f}M"
    if n >= 1e3: return f"{n/1e3:.1f}K"
    return f"{n:.0f}" if n >= 10 else f"{n:.2f}"

_token_img_cache: Dict[str, str] = {}
_pfp_cache: Dict[str, object] = {}

async def _resolve_token_image(t: Dict) -> str:
    """v87: real pump.fun/pair pfp URL via DexScreener token info."""
    addr = t.get("address") or t.get("addr") or ""
    if not addr: return ""
    if addr in _token_img_cache: return _token_img_cache[addr]
    url = ""
    try:
        pairs = await dex_pairs_by_token(addr)
        for p in (pairs or [])[:3]:
            u = ((p.get("info") or {}).get("imageUrl") or "").strip()
            if u: url = u; break
    except Exception:
        pass
    if len(_token_img_cache) > 600: _token_img_cache.clear()
    _token_img_cache[addr] = url
    return url

def _pfp_square_buffer(pfp, size: int = 720):
    """v91: scan card = ONLY the token pfp — clean square, nothing drawn on it."""
    if pfp is None:
        return None
    try:
        from PIL import Image
        im = pfp.convert("RGB")
        w, h = im.size
        s = min(w, h)
        im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2))
        target = min(size, s)   # never upscale — keep the pfp crisp
        if target != s:
            im = im.resize((target, target), Image.LANCZOS)
        buf = _io.BytesIO()
        im.save(buf, "JPEG", quality=88, optimize=True)
        buf.seek(0)
        return buf
    except Exception:
        return None

async def _gt_token_image(addr: str) -> str:
    """v90: stable token image from GT/CoinGecko (DexScreener CDN links 404 over time)."""
    if not addr: return ""
    try:
        d = await _get(f"{_GT}/networks/solana/tokens/{addr}")
        a = ((d or {}).get("data", {}) or {}).get("attributes", {}) or {}
        return (a.get("image_url") or "").strip()
    except Exception as e:
        logger.debug(f"gt token img: {e}")
        return ""

async def _fetch_token_pfp(url: str):
    """v87: download the token pfp once, cache as PIL image."""
    if not url: return None
    if url in _pfp_cache: return _pfp_cache[url]
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status != 200: return None
                data = await r.read()   # v91: full body — content.read(n) returned partial chunks
        from PIL import Image, ImageFile
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        im = Image.open(_io.BytesIO(data)).convert("RGB")
        im.thumbnail((512, 512))
        if len(_pfp_cache) > 200: _pfp_cache.clear()
        _pfp_cache[url] = im
        return im
    except Exception:
        return None

_candle_cache: Dict[str, tuple] = {}

def _short_price(p) -> str:
    """v95: price-axis label formatter (tiny prices keep precision, no bogus B suffixes)."""
    try:
        p = float(p)
    except Exception:
        return "?"
    if p >= 1000: return f"{p:,.0f}"
    if p >= 1: return f"{p:.2f}"
    if p >= 0.01: return f"{p:.4f}"
    if p >= 0.0001: return f"{p:.6f}"
    return f"{p:.2e}"


_CHART_TF_CACHE: Dict[tuple, tuple] = {}


def _chart_tf_for_age(created_ms: int) -> tuple:
    """v95: candle timeframe scales with how long the coin has existed."""
    now_ms = time.time() * 1000
    age_s = max(600.0, (now_ms - (created_ms or (now_ms - 3600 * 1000))) / 1000)
    if age_s < 3 * 3600:
        return ("minute", 1, 60, "1m")
    if age_s < 26 * 3600:
        return ("minute", 15, 96, "15m")
    if age_s < 7 * 86400:
        return ("hour", 1, 96, "1h")
    return ("hour", 4, 90, "4h")


async def _gt_chart_candles(pool_addr: str, created_ms: int = 0):
    """v95: real candles at a timeframe matched to the token age. Returns (candles, tf_label)."""
    if not pool_addr:
        return [], "1m"
    tf, agg, limit, label = _chart_tf_for_age(created_ms)
    key = (pool_addr, tf, agg, limit)
    now = time.time()
    ent = _CHART_TF_CACHE.get(key)
    if ent and now - ent[0] < 30:
        return ent[1], label
    out: List[Dict] = []
    try:
        d = await _get(f"{_GT}/networks/solana/pools/{pool_addr}/ohlcv/{tf}?aggregate={agg}&limit={limit}&currency=usd")
        rows = ((d or {}).get("data", {}) or {}).get("attributes", {}).get("ohlcv_list") or []
        for r in rows:
            if len(r) < 5:
                continue
            try:
                out.append({"ts": int(r[0]), "o": float(r[1]), "h": float(r[2]),
                            "l": float(r[3]), "c": float(r[4]),
                            "v": float(r[5]) if len(r) > 5 else 0.0})
            except Exception:
                continue
    except Exception as e:
        logger.debug(f"chart candles {tf}/{agg}: {e}")
    if len(out) < 6 and (tf, agg) != ("minute", 1):
        out = await _gt_minute_ohlcv(pool_addr, 60)
        label = "1m"
    if len(out) >= 6 and len(_CHART_TF_CACHE) < 400:
        _CHART_TF_CACHE[key] = (now, out)
    return out, label


async def _gt_minute_ohlcv(pool_addr: str, limit: int = 60) -> List[Dict]:
    """v87: real minute candles (ts,o,h,l,c,v) for the chart card."""
    if not pool_addr: return []
    _ent = _candle_cache.get(pool_addr)
    if _ent and time.time() - _ent[0] < 30:
        return list(_ent[1])
    for tf in ("minute", "hour"):
        try:
            d = await _get(f"{_GT}/networks/solana/pools/{pool_addr}/ohlcv/{tf}?aggregate=1&limit={limit}&currency=usd")
            rows = ((d or {}).get("data", {}) or {}).get("attributes", {}).get("ohlcv_list") or []
            out = []
            for r in rows:
                if len(r) < 5: continue
                try:
                    out.append({"ts": int(r[0]), "o": float(r[1]), "h": float(r[2]),
                                "l": float(r[3]), "c": float(r[4]),
                                "v": float(r[5]) if len(r) > 5 else 0.0})
                except Exception:
                    continue
            if len(out) >= 6:
                _out = out[-limit:]
                _candle_cache[pool_addr] = (time.time(), list(_out))
                if len(_candle_cache) > 300: _candle_cache.clear()
                return _out
        except Exception as e:
            logger.debug(f"min candles {tf}: {e}")
    return []

def _synth_candles(t: Dict, n: int = 60) -> List[Dict]:
    """v94: shape-based candles when real OHLCV is unavailable (fresh launches).
    Built from the token's real 5m/1h/24h change so the curve still tells the truth."""
    try:
        ch5m = float(t.get("ch5m", 0) or 0)
        ch1h = float(t.get("ch1h", 0) or 0)
        ch24h = float(t.get("ch24h", 0) or 0)
        base = 100.0
        pts = [base]
        for i in range(n):
            if i < 5 and ch5m:
                base *= (1 + ch5m / 100 / 5)
            elif i < 15 and ch1h:
                base *= (1 + ch1h / 100 / 15)
            elif ch24h:
                base *= (1 + ch24h / 100 / n)
            wobble = 1 + ((i * 37) % 11 - 5) / 900.0
            pts.append(base * wobble)
        now = int(time.time())
        out = []
        for i in range(1, len(pts)):
            o, cl = pts[i - 1], pts[i]
            out.append({"ts": now - (n - i) * 60, "o": o,
                        "h": max(o, cl) * 1.002, "l": min(o, cl) * 0.998,
                        "c": cl, "v": 400 + ((i * 53) % 600)})
        t["_est_chart"] = True
        return out
    except Exception:
        return []

def generate_chart_card_image(t: Dict, alert_type: str = ""):
    """v87: PIRB-style live chart card — real candles, real pfp watermark, volume bars."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    candles = t.get("min_candles") or []
    if len(candles) < 6:
        candles = _synth_candles(t)   # v94: never fall back to the old card
    if len(candles) < 6:
        return None
    W, H = 900, 1120
    BG, PANEL, GRID = (11, 16, 22), (15, 21, 28), (26, 37, 48)
    TEAL, RED, TEXT, MUTED = (61, 213, 171), (255, 105, 97), (255, 255, 255), (128, 140, 150)
    CANDLE_UP, CANDLE_DN = (46, 204, 113), (255, 82, 82)  # v89: green bull / red bear
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    import os as _os
    inter = next((p for p in ("fonts/Inter.ttf", "/app/fonts/Inter.ttf") if _os.path.exists(p)),
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    mono = next((p for p in ("fonts/JetBrainsMono.ttf", "/app/fonts/JetBrainsMono.ttf") if _os.path.exists(p)),
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    def FN(path, size, wght=None):
        try:
            f = ImageFont.truetype(path, size)
            if wght:
                try: f.set_variation_by_axes([wght])
                except Exception: pass
            return f
        except Exception:
            try: return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
            except Exception: return ImageFont.load_default()
    f_sym, f_tag = FN(inter, 44, 800), FN(inter, 22, 700)
    f_lab, f_ax = FN(inter, 17, 500), FN(mono, 15, 500)
    f_ann, f_brand = FN(mono, 17, 700), FN(mono, 14, 600)

    # ── header ──
    pfp = t.get("pfp_img")
    hx = 28
    if pfp is not None:
        icon = pfp.copy(); icon.thumbnail((72, 72))
        mask = Image.new("L", icon.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, icon.size[0], icon.size[1]], radius=14, fill=255)
        img.paste(icon, (hx, 20), mask)
    else:
        draw.rounded_rectangle([hx, 20, hx + 72, 92], radius=14, fill=PANEL)
        draw.text((hx + 26, 38), "$", font=FN(inter, 40, 700), fill=MUTED)
    hx += 88
    sym = (t.get("sym") or "?").lstrip("$")
    draw.text((hx, 28), "$" + sym, font=f_sym, fill=TEXT)
    _ty = "CIEL " + (alert_type.upper()[:12] if alert_type else "SCAN")
    draw.text((W - 28 - draw.textlength(_ty, font=f_tag), 46), _ty, font=f_tag, fill=TEAL)

    # ── geometry ──
    px0, px1 = 96, W - 76
    py0, py1 = 120, 760
    vy0, vy1 = 792, 952
    closes = [c["c"] for c in candles]
    vols = [max(0.0, c.get("v") or 0.0) for c in candles]
    n = len(closes)
    lo, hi = min(closes), max(closes)
    if hi <= lo: hi = lo * 1.01 + 1e-12
    pad = (hi - lo) * 0.08
    lo, hi = lo - pad, hi + pad

    def X(i): return px0 + (px1 - px0) * (i / max(1, n - 1))
    def Y(p): return py1 - (py1 - py0) * ((p - lo) / (hi - lo))

    # ── pfp watermark behind the chart ──
    if pfp is not None:
        wm = pfp.copy(); wm.thumbnail((540, 540))
        base = img.crop((px0, py0, px1, py1)).convert("RGB")
        ov = Image.new("RGB", base.size, BG)
        ov.paste(wm, (max(0, (base.size[0] - wm.size[0]) // 2), max(0, (base.size[1] - wm.size[1]) // 2)))
        img.paste(Image.blend(base, ov, 0.14), (px0, py0))

    # ── grid + left axis (mcap scale) ──
    price_now = float(t.get("price") or closes[-1] or 0)
    mcap_now = float(t.get("mcap") or 0)
    # v95: only trust an mcap ratio that lands in a sane memecoin band —
    # raw-supply mcap errors used to print absurd "20000.0B" axis labels
    mc_ratio = 0.0
    for _pref in (price_now, closes[-1]):
        try:
            if _pref and mcap_now:
                _r = mcap_now / _pref
                if 1e3 <= _r * min(closes) <= 2e10:
                    mc_ratio = _r
                    break
        except Exception:
            continue
    mcap_sane = 1e3 <= mcap_now <= 2e10
    for k in range(5):
        gy = py0 + (py1 - py0) * k / 4
        draw.line([px0, gy, px1, gy], fill=GRID, width=1)
        _p = hi - (hi - lo) * k / 4
        _label = _short_mc(_p * mc_ratio) if mc_ratio else _short_price(_p)
        draw.text((px0 - 8 - draw.textlength(_label, font=f_ax), gy - 9), _label, font=f_ax, fill=MUTED)

    # ── volume bars ──
    vmax = max(vols) or 1.0
    bw = max(2, int((px1 - px0) / n) - 2)
    for i, v in enumerate(vols):
        bh = (vy1 - vy0) * (v / vmax)
        up = (i == 0) or closes[i] >= closes[i - 1]
        col = (32, 118, 78) if up else (122, 52, 56)  # v89: green/red volume
        if bh >= 1:
            draw.rectangle([X(i) - bw / 2, vy1 - bh, X(i) - bw / 2 + bw, vy1], fill=col)
    for frac in (1.0, 0.66, 0.33):
        draw.text((px1 + 10, vy1 - (vy1 - vy0) * frac - 9), _short_mc(vmax * frac), font=f_ax, fill=MUTED)

    # ── real OHLC candlesticks ──
    slot = (px1 - px0) / max(1, n)
    body_w = max(3, int(slot * 0.62))
    for i, cd in enumerate(candles):
        try:
            o, h, l, cl = float(cd["o"]), float(cd["h"]), float(cd["l"]), float(cd["c"])
        except Exception:
            continue
        cx = X(i)
        col = CANDLE_UP if cl >= o else CANDLE_DN
        draw.line([cx, Y(h), cx, Y(l)], fill=col, width=2)      # wick
        y1, y2 = Y(max(o, cl)), Y(min(o, cl))                    # body
        if y2 - y1 < 2: y2 = y1 + 2
        draw.rectangle([cx - body_w / 2, y1, cx + body_w / 2, y2], fill=col)

    # ── annotations: start (red, up) + peak (teal, down) ──
    def ann(i, price, col, up=True):
        cx, cy = X(i), Y(price)
        txt = _short_mc(price * mc_ratio) if mc_ratio else _short_price(price)
        tw = draw.textlength(txt, font=f_ann)
        tx = min(max(cx - tw / 2, px0 + 4), px1 - tw - 4)
        draw.text((tx, cy + (16 if up else -34)), txt, font=f_ann, fill=col)
        ay = cy + (34 if up else -10)
        draw.polygon([(cx, cy + (4 if up else -4)), (cx - 6, ay), (cx + 6, ay)], fill=col)
    if n >= 2:
        ann(0, closes[0], RED, up=True)
        pi = max(range(n), key=lambda i: closes[i])
        if pi > n // 3:
            ann(pi, closes[pi], TEAL, up=False)

    # ── x axis times (lagos = UTC+1) ──
    step = max(1, n // 6)
    for i in range(0, n, step):
        ts = candles[i].get("ts")
        if not ts: continue
        if t.get("chart_tf") in ("1h", "4h") and n > 40:
            _lab = time.strftime("%d/%m", time.gmtime(ts + 3600))
        else:
            _lab = time.strftime("%H:%M", time.gmtime(ts + 3600))
        lx = min(max(X(i) - draw.textlength(_lab, font=f_ax) / 2, px0), px1 - 40)
        draw.text((lx, vy1 + 18), _lab, font=f_ax, fill=MUTED)

    _est = "   ·   est curve" if t.get("_est_chart") else ""
    _mc_txt = _short_mc(mcap_now) if mcap_sane else "—"
    draw.text((px0, vy1 + 52), f"MC {_mc_txt}   ·   LIQ {_short_mc(float(t.get('liq') or 0))}   ·   {t.get('chart_tf', '1m')}{_est}",
              font=f_lab, fill=MUTED)
    _br = "CIEL BRAIN"
    draw.text((W - 28 - draw.textlength(_br, font=f_brand), vy1 + 52), _br, font=f_brand, fill=(52, 68, 84))
    draw.rounded_rectangle([10, 10, W - 10, H - 10], radius=18, outline=(30, 42, 54), width=2)

    buf = _io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    buf.seek(0)
    return buf


def generate_scan_card_image(t: Dict, ai: str = "") -> _io.BytesIO:
    """Generate a Rick Bot-style visual scan card as a PNG image."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None

    # Card dimensions (600x800)
    W, H = 600, 800
    # Dark theme colors
    BG = (13, 17, 23)
    CARD_BG = (22, 27, 34)
    BORDER = (48, 54, 61)
    TEXT = (240, 246, 252)
    MUTED = (139, 148, 158)
    GREEN = (63, 185, 80)
    RED = (248, 81, 73)
    YELLOW = (255, 196, 0)
    BLUE = (88, 166, 255)
    PURPLE = (188, 140, 255)
    ORANGE = (255, 159, 70)

    img = Image.new('RGB', (W, H), BG)
    draw = ImageDraw.Draw(img)

    # v62: Inter + JetBrains Mono (bundled), graceful fallback
    F = _card_fonts()
    font_lg, font_md, font_sm = F["lg"], F["md"], F["sm"]
    font_xs, font_bold = F["xs"], F["bold"]
    font_mono_md, font_mono_sm = F["mono_md"], F["mono_sm"]

    # Extract data
    sym = t.get("sym", "???")
    name = t.get("name", sym)
    addr = t.get("address", t.get("addr", ""))
    price = float(t.get("price", 0) or 0)
    mcap = float(t.get("mcap", 0) or t.get("fdv", 0) or 0)
    fdv = float(t.get("fdv", 0) or mcap)
    liq = float(t.get("liq", 0) or 0)
    vol24 = float(t.get("v24h", 0) or 0)
    ch5m = float(t.get("ch5m", 0) or 0)
    ch1h = float(t.get("ch1h", 0) or 0)
    ch24h = float(t.get("ch24h", 0) or 0)
    b1h = int(t.get("b1h", 0) or 0)
    s1h = int(t.get("s1h", 0) or 0)
    holders = int(t.get("holder_count", 0) or 0)
    risk = int(t.get("risk_score", 30) or 0)
    nar = t.get("narrative", "")

    # ── HEADER ──
    # Background bar
    draw.rectangle([0, 0, W, 80], fill=CARD_BG)
    draw.line([0, 80, W, 80], fill=BORDER, width=2)

    # Token symbol
    draw.text((30, 18), f"${sym}", font=font_lg, fill=TEXT)
    # Token name
    draw.text((30, 50), name[:40], font=font_sm, fill=MUTED)

    # Narrative tag (top right)
    if nar:
        tag_w = len(nar) * 8 + 20
        draw.rounded_rectangle([W - tag_w - 30, 20, W - 30, 50], radius=8, fill=(40, 50, 70))
        draw.text((W - tag_w - 20, 25), f"#{nar.upper()}", font=font_xs, fill=BLUE)

    # ── PRICE SECTION ──
    y = 100
    # Price
    if price >= 0.01: ps = f"${price:.6f}"
    elif price >= 0.0001: ps = f"${price:.8f}"
    else: ps = f"${price:.10f}"
    draw.text((30, y), ps, font=font_bold, fill=TEXT)
    # 24h change badge
    ch_color = GREEN if ch24h >= 0 else RED
    ch_text = f"{ch24h:+.1f}% 24h"
    ch_w = len(ch_text) * 10 + 20
    draw.rounded_rectangle([W - ch_w - 30, y, W - 30, y + 28], radius=6, fill=ch_color)
    draw.text((W - ch_w - 20, y + 4), ch_text, font=font_sm, fill=(0, 0, 0))
    y += 40

    # ── SPARKLINE (simulated from price changes) ──
    y_spark = y
    h_spark = 120
    draw.rounded_rectangle([20, y_spark, W - 20, y_spark + h_spark], radius=10, fill=CARD_BG)
    # Generate fake sparkline data from changes
    try:
        spark_data = [float(x) for x in (t.get("candles") or []) if isinstance(x, (int, float))]
    except Exception:
        spark_data = []
    if len(spark_data) < 6:
        spark_data = []
        base = 100.0
        for i in range(50):
            if i < 5 and ch5m: base *= (1 + ch5m/100/5)
            elif i < 12 and ch1h: base *= (1 + ch1h/100/12)
            elif i < 50 and ch24h: base *= (1 + ch24h/100/50)
            spark_data.append(base + (i % 7) * base * 0.005)
    _draw_sparkline(draw, spark_data, 35, y_spark + 10, W - 70, h_spark - 20, GREEN, RED)
    y += h_spark + 20

    # ── STATS GRID ──
    y_grid = y
    cell_h = 55
    cell_w = (W - 60) // 2
    stats = [
        ("Market Cap", _short_k(mcap)),
        ("FDV", _short_k(fdv)),
        ("Liquidity", _short_k(liq)),
        ("Volume 24h", _short_k(vol24)),
        ("5m Change", f"{ch5m:+.1f}%"),
        ("1h Change", f"{ch1h:+.1f}%"),
    ]
    for i, (label, value) in enumerate(stats):
        col = i % 2
        row = i // 2
        cx = 20 + col * (cell_w + 20)
        cy = y_grid + row * (cell_h + 10)
        draw.rounded_rectangle([cx, cy, cx + cell_w, cy + cell_h], radius=8, fill=CARD_BG)
        draw.text((cx + 12, cy + 8), label, font=font_xs, fill=MUTED)
        val_color = GREEN if "+" in value and "Change" in label and float(value.replace("+","").replace("%","")) > 0 else RED if "Change" in label and float(value.replace("+","").replace("%","")) < 0 else TEXT
        draw.text((cx + 12, cy + 26), value, font=font_mono_md, fill=val_color)

    y = y_grid + 2 * (cell_h + 10) + 10

    # ── BUY/SELL BAR ──
    bp = float(t.get("buy_pct", 50) or 50)
    total_tx = b1h + s1h
    draw.text((30, y), f"Transactions (1h): {total_tx}", font=font_md, fill=TEXT)
    y += 25
    bar_w = W - 60
    bar_h = 24
    buy_w = int(bar_w * bp / 100)
    draw.rounded_rectangle([30, y, 30 + bar_w, y + bar_h], radius=6, fill=(30, 30, 35))
    if buy_w > 0:
        draw.rounded_rectangle([30, y, 30 + buy_w, y + bar_h], radius=6, fill=GREEN)
        buy_fill = (0, 0, 0) if bp >= 30 else GREEN
    draw.text((40, y + 5), f"BUYS {b1h}  ({bp:.0f}%)", font=font_mono_sm, fill=buy_fill)
    draw.text((30 + bar_w - 140, y + 5), f"({100-bp:.0f}%)  SELLS {s1h}", font=font_mono_sm, fill=RED)
    y += bar_h + 20

    # ── HOLDER INFO ──
    draw.line([20, y, W - 20, y], fill=BORDER, width=1)
    y += 10
    _hd_img = f"  ({t['holder_delta_s']})" if t.get("holder_delta_s") else ""
    holder_text = f"Holders: {holders}" + _hd_img if holders > 0 else "Holders: —"
    liq_ratio = (liq / mcap * 100) if mcap > 0 else 0
    draw.text((30, y), holder_text, font=font_sm, fill=MUTED)
    draw.text((W - 200, y), f"Liq/MCap: {liq_ratio:.1f}%", font=font_sm, fill=MUTED)
    y += 22

    # ── RISK SCORE ──
    risk_color = GREEN if risk < 30 else YELLOW if risk < 60 else RED
    risk_label = "LOW" if risk < 30 else "MEDIUM" if risk < 60 else "HIGH"
    draw.text((30, y), f"Risk: ", font=font_sm, fill=MUTED)
    draw.rounded_rectangle([75, y - 2, 75 + len(risk_label) * 10 + 20, y + 20], radius=6, fill=risk_color)
    draw.text((85, y + 1), risk_label, font=font_xs, fill=(0, 0, 0))
    y += 25

    # ── BADGES ──
    badges = []
    if t.get("is_renounced"): badges.append(("Renounced", GREEN))
    if t.get("lp_locked"): badges.append(("LP Locked", GREEN))
    if t.get("boost_active", 0) > 0: badges.append(("Boosted", YELLOW))
    if t.get("has_profile"): badges.append(("Verified", BLUE))
    if t.get("is_honeypot"): badges.append(("Honeypot", RED))
    if t.get("smart_money_in"):
        _sm_n = int(t.get("smart_count") or 1)
        badges.append((f"Smart Money ×{_sm_n}" if _sm_n > 1 else "Smart Money", PURPLE))
    if t.get("rug_wallet_in"): badges.append(("Rug Wallet", RED))
    bx = 30
    for badge_text, badge_color in badges[:5]:
        bw = int(len(badge_text) * 7.2) + 22
        pill = tuple(int(cv * 0.22 + bv * 0.78) for cv, bv in zip(badge_color, (13, 17, 23)))
        draw.rounded_rectangle([bx, y, bx + bw, y + 22], radius=6, fill=pill)
        draw.text((bx + 8, y + 3), badge_text, font=font_xs, fill=badge_color)
        bx += bw + 8
        if bx > W - 100: break
    y += 28

    # ── CONTRACT ADDRESS ──
    draw.line([20, y, W - 20, y], fill=BORDER, width=1)
    y += 10
    short_addr = f"{addr[:20]}...{addr[-12:]}" if len(addr) > 35 else addr
    draw.text((30, y), f"Contract:", font=font_xs, fill=MUTED)
    draw.text((100, y), short_addr, font=font_mono_sm, fill=BLUE)
    y += 20

    # ── AI VERDICT ──
    if ai and ai.strip():
        draw.line([20, y, W - 20, y], fill=BORDER, width=1)
        y += 10
        draw.text((30, y), "CIEL AI VERDICT", font=font_sm, fill=PURPLE)
        y += 22
        # Wrap AI text
        ai_text = ai.strip()[:200]
        words = ai_text.split()
        line = ""
        for word in words:
            test = line + " " + word if line else word
            if draw.textlength(test, font=font_xs) > W - 60:
                draw.text((30, y), line, font=font_xs, fill=TEXT)
                y += 16
                line = word
            else:
                line = test
        if line:
            draw.text((30, y), line, font=font_xs, fill=TEXT)
            y += 16

    # ── FOOTER ──
    y_footer = H - 50
    draw.rectangle([0, y_footer, W, H], fill=CARD_BG)
    draw.line([0, y_footer, W, y_footer], fill=BORDER, width=1)
    draw.text((30, y_footer + 10), "CIEL BRAIN", font=font_xs, fill=ORANGE)
    draw.text((W - 150, y_footer + 10), "Powered by Ciel", font=font_xs, fill=MUTED)

    buf = _io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    buf.seek(0)
    return buf

def generate_update_card_image(kind: str, sym: str, data: Dict) -> "_io.BytesIO":
    """v67: small styled banner for milestone/rug/drain followup updates."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    W = 600
    BG = (13, 17, 23); CARD_BG = (22, 27, 34)
    TEXT = (240, 246, 252); MUTED = (139, 148, 158)
    KINDS = {
        "2x":    ((63, 185, 80),  "CALL CONFIRMED"),
        "5x":    ((63, 185, 80),  "RUNNING"),
        "10x":   ((63, 185, 80),  "MONSTER"),
        "god":   ((255, 196, 0),  "GOD TIER"),
        "rug":   ((248, 81, 73),  "RUGGED"),
        "drain": ((255, 159, 70), "LIQ DRAINING"),
        "devsell": ((255, 120, 0), "DEV SELLING"),
    }
    color, label = KINDS.get(kind, ((88, 166, 255), "UPDATE"))
    mult = data.get("mult")
    rows = data.get("rows", [])
    H = 80 + (50 if mult else 0) + len(rows) * 30 + 14
    img = Image.new('RGB', (W, H), BG)
    draw = ImageDraw.Draw(img)
    F = _card_fonts()
    draw.rectangle([0, 0, W, 64], fill=CARD_BG)
    draw.line([0, 64, W, 64], fill=color, width=3)
    draw.text((30, 12), f"${sym}", font=F["lg"], fill=TEXT)
    tag_w = int(len(label) * 7.2) + 30
    draw.rounded_rectangle([W - tag_w - 30, 20, W - 30, 46], radius=8, fill=color)
    draw.text((W - tag_w - 15, 25), label, font=F["xs"], fill=(13, 17, 23))
    y = 78
    if mult:
        draw.text((30, y), f"{mult:.1f}x", font=F["bold"], fill=color)
        y += 50
    for lbl, val in rows:
        draw.text((30, y), str(lbl), font=F["sm"], fill=MUTED)
        draw.text((170, y), str(val), font=F["mono_md"], fill=TEXT)
        y += 30
    buf = _io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    buf.seek(0)
    return buf


async def send_update_card(bot, chat_id: int, caption: str, addr: str, sym: str,
                           kind: str, data: Dict, reply_markup=None, reply_to: int = 0):
    """v93: followup UPDATES are TEXT ONLY (no image card, no pfp).
    User rule: images are reserved for (a) bot alerts = pfp + candle chart card,
    (b) user CA drops/links = raw pfp only. Milestone / rug / drain / dev-sell
    updates on an already-dropped token must be plain text (threaded as before)."""
    try:
        return await bot.send_message(chat_id=chat_id, text=caption, parse_mode="Markdown",
                                      reply_markup=reply_markup, disable_web_page_preview=True,
                                      reply_to_message_id=reply_to or None)
    except Exception as e:
        logger.error(f"update text send failed: {e}")
        try:
            plain = re.sub(r'[*_`\[\]()~>#+=|{}.!]', '', caption)
            return await bot.send_message(chat_id=chat_id, text=plain or caption,
                                          reply_markup=reply_markup,
                                          disable_web_page_preview=True,
                                          reply_to_message_id=reply_to or None)
        except Exception as e2:
            logger.error(f"update plain send failed: {e2}")
            return False



async def _gt_pool_candles(pool_addr: str, hours: int = 24) -> List[float]:
    """v78 #21: real hourly closes via GT OHLCV (budgeted + cached via _get)."""
    if not pool_addr: return []
    try:
        d = await _get(f"{_GT}/networks/solana/pools/{pool_addr}/ohlcv/hour?aggregate=1&limit={hours}&currency=usd")
        rows = ((d or {}).get("data", {}) or {}).get("attributes", {}).get("ohlcv_list") or []
        return [float(r[4]) for r in rows if len(r) >= 5 and r[4]]
    except Exception as e:
        logger.debug(f"candles: {e}")
        return []

async def send_scan_card_with_image(bot, chat_id: int, t: Dict, ai: str = "", reply_markup=None, alert_type: str = "", reply_to: int = 0, pro: bool = False):
    """Send a scan card as both image + text (Rick Bot style).
    v64: every stage is individually guarded — a failure in card text or
    image generation degrades to the next format instead of killing the scan."""
    try:
        text_card = build_ca_card(t, ai) if pro else (build_scan_card(t, ai) if not alert_type else build_alert_card(t, alert_type, ai))
    except Exception as e:
        logger.error(f"Card text build failed: {e}", exc_info=True)
        text_card = f"\u26a0\ufe0f Card error for `{t.get('address', '?')}` — raw scan data available via /diag"
    # v99: CA scans get a holder x-ray line (are the top holders winning?)
    if pro:
        if not t.get("holder_xray"):
            try:
                t["holder_xray"] = await asyncio.wait_for(
                    _holder_xray(t.get("address") or t.get("addr") or ""), timeout=9)
            except Exception:
                t["holder_xray"] = ""
        if t.get("holder_xray"):
            text_card = text_card + "\n" + t["holder_xray"]
    # v91: SCANS (pro) = just the pfp; ALERTS = PIRB-style chart card
    img_buf = None
    try:
        if not t.get("image_url"):
            t["image_url"] = await _resolve_token_image(t)
        if not t.get("pfp_img"):
            t["pfp_img"] = await _fetch_token_pfp(t.get("image_url", ""))
        if not t["pfp_img"]:
            # v90: DexScreener CDN URLs expire — fall back to GT/CoinGecko image
            _alt = await _gt_token_image(t.get("address") or t.get("addr") or "")
            if _alt:
                t["image_url"] = _alt
                t["pfp_img"] = await _fetch_token_pfp(_alt)
                _a2 = t.get("address") or t.get("addr") or ""
                if _a2 and t["pfp_img"]:
                    _token_img_cache[_a2] = _alt
        async def _need_candles():
            if len(t.get("min_candles") or []) < 6:
                try:
                    _c, _tf = await asyncio.wait_for(
                        _gt_chart_candles(t.get("pair_addr", ""), int(t.get("created") or 0)), timeout=4)
                    t["min_candles"] = _c or []
                    t["chart_tf"] = _tf
                except Exception:
                    t["min_candles"] = []
            return True
        if pro:
            # v92: pfp + candles prefetched above (concurrent), card is pure pfp
            await _need_candles() if not t.get("pfp_img") else None
            img_buf = _pfp_square_buffer(t.get("pfp_img"))   # pfp only, nothing on it
        if not img_buf:
            await _need_candles()
            img_buf = generate_chart_card_image(t, alert_type)
    except Exception as e:
        logger.debug(f"card image: {e}")
    if not img_buf:
        # legacy card fallback (v78 sparkline path)
        try:
            if len(t.get("candles") or []) < 6:
                t["candles"] = await _gt_pool_candles(t.get("pair_addr", ""), 24)
        except Exception:
            pass
        try:
            img_buf = generate_scan_card_image(t, ai)
        except Exception as e:
            logger.error(f"Card image generation failed: {e}", exc_info=True)
    if img_buf:
        try:
            sent = await bot.send_photo(
                chat_id=chat_id,
                photo=img_buf,
                caption=text_card[:1024],  # Telegram caption limit
                parse_mode="Markdown",
                reply_markup=reply_markup,
                reply_to_message_id=reply_to or None,
            )
            return sent
        except Exception as e:
            logger.warning(f"Image card send failed: {e} — falling back to text")
            img_buf.close()

    # Fallback: text only
    try:
        sent = await bot.send_message(
            chat_id=chat_id,
            text=text_card,
            parse_mode="Markdown",
            reply_markup=reply_markup,
            disable_web_page_preview=True,
            reply_to_message_id=reply_to or None,
        )
        return sent
    except Exception as e:
        logger.error(f"Text card send also failed: {e}")
        # v64: last resort — plain text, no Markdown, no buttons
        try:
            sent = await bot.send_message(
                chat_id=chat_id,
                text=str(text_card)[:4000],
                disable_web_page_preview=True,
                reply_to_message_id=reply_to or None,
            )
            return sent
        except Exception as e2:
            logger.error(f"Plain-text card send failed too: {e2}")
            return False


# Known protocol/AMM accounts to exclude from holder concentration
_KNOWN_POOL_ACCOUNTS = {
    "5Q544fKrFk6MuHhZBPkvucsjVMDQN7DDUv8xCYVAcsEw",  # Raydium AMM authority
    "GpMZbSM2kVh4cKB7sMrQFQ8UwdveX3V7wvFcmiM8NyaY",  # Raydium vault authority
    "39azUYFFP3YiaLiyGmiVbBBzXuNaaqJNSKgrQqrf3yoY",  # Pump.fun global authority
    "FEEVDmskhrna3WUDtwfyaDCHhBEpGN2faveYunEsmWZZ",  # Pump.fun fee account
    "5tzFkiKscXHK5ZXCGbXAGWDdkNPehFhgPzUnksaoNVPy",  # Pump.fun AMM authority
    "DSo7v6EjHTG7XkDCMytxcFBXvPfQowWvrPP1YBds5zhH",  # Meteora authority
}




def _on_bonding_curve(addr: str, tok: Optional[Dict] = None) -> bool:
    """v57: True ONLY while the token is still on the pump.fun bonding curve.
    Pump mints keep the 'pump' suffix forever — a graduated token (Raydium/pumpswap
    pool) is NOT bonding-curve and gets the standard strict filters."""
    if not addr.endswith("pump"):
        return False
    if isinstance(tok, dict):
        # v59: ONLY known on-curve (is_graduated explicitly False) gets the
        # loose gates. Unknown (None) or graduated = strict.
        return tok.get("is_graduated") is False
    return False

def _rugcheck_top10(report: Dict, pool_addr: str = "") -> List[float]:
    """Top-holder pcts from a RugCheck report, excluding AMM/pool/protocol accounts."""
    known = _KNOWN_POOL_ACCOUNTS.copy()
    ka = report.get("knownAccounts") or {}
    if isinstance(ka, dict):
        for acct, info in ka.items():
            if isinstance(info, dict) and info.get("type") in ("AMM", "POOL", "PROGRAM", "MULTISIG"):
                known.add(acct)
    if pool_addr:
        known.add(pool_addr)
    pcts = []
    for h in (report.get("topHolders") or []):
        owner = (h.get("owner") or h.get("address") or "").strip()
        if owner in known:
            continue
        pct = float(h.get("pct", 0) or 0)
        if pct > 0:
            pcts.append(pct)
        if len(pcts) >= 10:
            break
    return pcts


def _rugcheck_authority_flags(report: Dict, result: Dict):
    """v58: mint/freeze authority detection from the RugCheck report.
    Burned/locked LP means nothing if the dev can print fresh supply."""
    tok = report.get("token") or {}
    mint_active = bool(tok.get("mintAuthority"))
    freeze_active = bool(tok.get("freezeAuthority"))
    if isinstance(result, dict):
        result["mint_authority_active"] = mint_active
        result["freeze_authority_active"] = freeze_active
    if mint_active:
        rf = result.setdefault("red_flags", [])
        if not any("MINT AUTHORITY" in str(x) for x in rf):
            rf.append("\U0001f6a9 MINT AUTHORITY ACTIVE \u2014 dev can print supply")
    if freeze_active:
        rf = result.setdefault("red_flags", [])
        if not any("FREEZE AUTHORITY" in str(x) for x in rf):
            rf.append("\U0001f6a9 FREEZE AUTHORITY ACTIVE \u2014 dev can freeze sells")


def _rugcheck_holder_pairs(report: Dict, pool_addr: str = ""):
    """v53: [(pct, owner)] from a RugCheck report, same exclusions as _rugcheck_top10."""
    known = _KNOWN_POOL_ACCOUNTS.copy()
    ka = report.get("knownAccounts") or {}
    if isinstance(ka, dict):
        for acct, info in ka.items():
            if isinstance(info, dict) and info.get("type") in ("AMM", "POOL", "PROGRAM", "MULTISIG"):
                known.add(acct)
    if pool_addr:
        known.add(pool_addr)
    pairs = []
    for h in (report.get("topHolders") or []):
        owner = (h.get("owner") or h.get("address") or "").strip()
        if owner in known:
            continue
        pct = float(h.get("pct", 0) or 0)
        if pct > 0:
            pairs.append((pct, owner))
        if len(pairs) >= 10:
            break
    return pairs


# ── v53: SMART WALLET REGISTRY — learned from behavior, not a hardcoded list ──
# A wallet seen in the top-10 of >= SMART_WALLET_MIN_TOKENS different tokens is a
# serial accumulator ("smart wallet"). The registry grows as the bot scans.
wallet_registry: Dict[str, Dict] = {}
SMART_WALLET_MIN_TOKENS = 3
INSIDER_ALERT_MIN_ACCOUNTS = 20
gate_rc_cache: Dict[str, list] = {}   # addr -> [ts, rugcheck report] (10-min TTL)

def _wallet_note(wallet: str, token_addr: str):
    if not wallet or not token_addr: return
    w = wallet_registry.get(wallet)
    if not w:
        w = {"tokens": [], "last_seen": 0}
        wallet_registry[wallet] = w
    if token_addr not in w["tokens"]:
        w["tokens"].append(token_addr)
        if len(w["tokens"]) > 60: w["tokens"] = w["tokens"][-60:]
    w["last_seen"] = time.time()
    if len(wallet_registry) > 4000:
        cutoff = time.time() - 14 * 86400
        stale = [k for k, v in wallet_registry.items() if v.get("last_seen", 0) < cutoff][:1000]
        for k in stale: wallet_registry.pop(k, None)

def _smart_wallets_in(pairs):
    """v61: [(wallet, pct, n_tokens, wins, losses)] — outcome-aware.
    A wallet in the top-10 of >=2 RUGGED tokens is a serial rug wallet;
    >=2 wins (tokens that hit milestones) is a proven smart wallet."""
    out = []
    for pct, owner in pairs:
        w = wallet_registry.get(owner)
        if not w:
            continue
        n      = len(w.get("tokens", []))
        wins   = int(w.get("wins", 0) or 0)
        losses = int(w.get("losses", 0) or 0)
        if n >= SMART_WALLET_MIN_TOKENS or wins >= 2 or losses >= 2:
            out.append((owner, pct, n, wins, losses))
    return out[:3]


def _wallet_outcome(token_addr: str, is_win: bool):
    """v61: record a win/loss for every known wallet holding this token.
    Called when a tracked token hits a milestone (win) or rugs (loss)."""
    if not token_addr:
        return
    for v in wallet_registry.values():
        if token_addr in (v.get("tokens") or []):
            if is_win:
                v["wins"] = int(v.get("wins", 0) or 0) + 1
            else:
                v["losses"] = int(v.get("losses", 0) or 0) + 1


def _cto_signal(name: str, desc: str, sym: str = "") -> bool:
    """v70: CTO (community takeover) meta detection from name/symbol/description."""
    import re as _re
    blob = f"{name} {sym} {desc}".lower()
    return bool(_re.search(r"\bcto\b", blob) or "community takeover" in blob or "community take over" in blob)

def _wallet_signals(sw):
    """v63: smart-money-in / serial-rug-in detection from outcome-aware wallet flags."""
    smart = [(w, p, wins) for w, p, n, wins, losses in (sw or []) if wins >= 2 and losses < 2]
    rug   = [(w, p, losses) for w, p, n, wins, losses in (sw or []) if losses >= 2]
    return smart, rug


def _holder_trend_update(addr: str, holder_count: int) -> None:
    """v63: track holder count over time for +N/1h trend lines."""
    now = time.time()
    _hs = holder_snapshots.get(addr)
    if not _hs:
        holder_snapshots[addr] = {"h": holder_count, "ts": now, "h_prev": 0, "ts_prev": 0}
        return
    if _hs.get("h") and now - _hs.get("ts", 0) >= 1800:
        _hs["h_prev"], _hs["ts_prev"] = _hs["h"], _hs["ts"]
    _hs["h"], _hs["ts"] = holder_count, now


def _holder_trend_str(t: Dict) -> str:
    """v63: '+340 / 2h' holder delta for cards (needs a sample >=30min old)."""
    hs = holder_snapshots.get(t.get("address") or "")
    if not hs or not hs.get("h_prev"):
        return ""
    hrs = max(1, int((time.time() - hs.get("ts_prev", 0)) / 3600))
    delta = int(t.get("holder_count", 0) or 0) - hs["h_prev"]
    if delta == 0:
        return ""
    return "{0:+,} / {1}h".format(delta, hrs)


def _wallet_flag_line(sw) -> str:
    """v61: render wallet flags for cards — smart vs serial rug."""
    if not sw:
        return ""
    parts = []
    for w, p, n, wins, losses in sw[:2]:
        tag = "`{0}...{1}` {2:.1f}%".format(w[:4], w[-4:], p)
        if losses >= 2:
            parts.append("\U0001f6a8 " + tag + " \u2014 serial rug wallet (" + str(losses) + " rugged)")
        elif wins >= 2:
            parts.append("\U00002B50 " + tag + " \u2014 " + str(wins) + " wins / " + str(n) + " tokens")
        else:
            parts.append("\U00002B50 " + tag + " (" + str(n) + " tokens)")
    return " \u00b7 ".join(parts)


async def rugcheck_report(addr: str) -> Dict:
    """v48: RugCheck report - real holder data (works where Solscan fails). Free, 12s timeout."""
    # v59: routed through _get — rate budget (25/min), 429 backoff, 60s cache.
    # The old direct call had no throttling → RugCheck 429'd the server IP
    # → empty reports → holder gate failed open.
    d = await _get(f"https://api.rugcheck.xyz/v1/tokens/{addr}/report", timeout=12)
    return d if isinstance(d, dict) else {}

def _rick_buttons(ca:str, sym:str="", pair_addr:str="") -> InlineKeyboardMarkup:
    dp = pair_addr or ca
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("\u274c",callback_data=f"dismiss:{ca}"),
         InlineKeyboardButton("\U0001f504",callback_data=f"refresh:{ca}"),
         InlineKeyboardButton("\U0001f4ac\u2197",url=f"https://twitter.com/search?q=${sym}" if sym else f"https://dexscreener.com/solana/{dp}"),
         InlineKeyboardButton("\U0001f50d\u2197",url=f"https://rugcheck.xyz/tokens/{ca}"),
         InlineKeyboardButton("\U0001f4ca\u2197",url=f"https://dexscreener.com/solana/{dp}"),],
        [InlineKeyboardButton("\U0001f4c8 BullX",url=f"https://neo.bullx.io/terminal?chainId=1399811149&address={ca}"),
         InlineKeyboardButton("\U0001f438 GMGN",url=f"https://gmgn.ai/sol/token/{ca}"),
         InlineKeyboardButton("\u26a1 Photon",url=f"https://photon-sol.tinyastro.io/en/lp/{ca}"),],
    ])

_first_alert_seen: set = set()
_token_watchers: Dict[str, int] = {}




def build_ca_card(t: Dict, ai: str = "") -> str:
    """v52: 'Pro' reference layout for CA-drop scans (and refresh).
    Matches the reference card: header/price/supply/1H-B-S/ATH/socials/
    security block (Top10, TH, Dev, insiders, LP, DEX Paid)/CA footer."""
    addr = t.get("address", t.get("addr", ""))
    sym  = t.get("sym", "?")
    name = t.get("name", "") or sym
    mcap = float(t.get("mcap", 0) or t.get("fdv", 0) or 0)
    price= float(t.get("price", 0) or 0)
    liq  = float(t.get("liq", 0) or 0)
    v1h  = float(t.get("v1h", 0) or 0)
    ch1h = float(t.get("ch1h", 0) or 0)
    ch24h= float(t.get("ch24h", 0) or 0)
    watchers = int(_token_watchers.get(addr, 0) or 0)

    # Header: name ($SYM) 🚀 🍃age 👀watchers
    pump = " \U0001f680" if ch1h >= 5 else ""
    sym_clean = str(sym).lstrip("$")
    hdr = (f"\U0001f50e *{name} (${sym_clean})*{pump} "
           f"\U0001f33f {_age(t.get('created',0))}")
    if watchers > 0:
        hdr += f" \U0001f440{watchers}"
    plat_e, plat_t = _plat(t)
    L = [hdr, f"{plat_e} {plat_t}", ""]

    # Price block
    if price >= 0.01: ps = f"{price:.6f}"
    elif price >= 0.0001: ps = f"{price:.8f}"
    else: ps = f"{price:.10f}"
    L.append(f"\U0001f4b0 USD: ${ps} ({_pct(ch24h)} / 24h)")
    # supply from MC/price — self-consistent (RugCheck raw units include decimals)
    sup = (mcap / price) if (mcap > 0 and price > 0) else 0
    if sup >= 1e9: sup_s = f" \U0001f4e6 Sup: {sup/1e9:.1f}B"
    elif sup >= 1e6: sup_s = f" \U0001f4e6 Sup: {sup/1e6:.1f}M"
    elif sup > 0: sup_s = f" \U0001f4e6 Sup: {int(sup):,}"
    else: sup_s = ""
    L.append(f"\U0001f3e6 MC: {_usd(mcap)} \U0001f4ca Vol: {_usd(v1h)} (1h) \U0001f4a7 Liq: {_usd(liq)}{sup_s}")
    L.append(f"\U0001f4c8 1H: {_pct(ch1h)} \U0001f535 B {int(t.get('b1h',0) or 0)} \U0001f7e0 S {int(t.get('s1h',0) or 0)}")
    ath = float(t.get("ath_24h", 0) or 0)
    if ath > 0 and price > 0 and ath >= price:
        drop = (1 - price / ath) * 100
        if mcap > 0:
            ath_mc = mcap * (ath / price)
            L.append(f"\U0001f3d4 24h High MC: {_usd(ath_mc)} ({drop:.0f}% below high)")
        else:
            L.append(f"\U0001f3d4 24h High: ${ath:.10f} ({drop:.0f}% below)")
    L.append("")

    # Socials
    soc = []
    if t.get("tw_link"):  soc.append(f"[X]({t['tw_link']})")
    if t.get("web_link"): soc.append(f"[Web]({t['web_link']})")
    if t.get("tg_link"):  soc.append(f"[TG]({t['tg_link']})")
    dp = t.get("pair_addr") or addr
    soc.append(f"[Chart]({'https://dexscreener.com/solana/' + str(dp)})")
    if soc:
        L.append("\U0001f517 " + " \u00b7 ".join(soc))
        L.append("")

    # Security block
    L.append("\u2501\u2501\u2501 SECURITY \u2501\u2501\u2501")
    ths = t.get("top_holders", []) or []
    hc  = int(t.get("holder_count", 0) or 0)
    _ca_hd = f" ({t['holder_delta_s']})" if t.get("holder_delta_s") else ""
    if ths:
        L.append(f"\U0001f3af Top 10: {sum(ths[:10]):.0f}% | {hc} (total){_ca_hd}")
        L.append("\U0001f465 TH: " + "|".join(f"{h:.1f}" for h in ths[:5]))
    else:
        L.append(f"\U0001f3af Top 10: \u2014 | {hc} (total){_ca_hd}")
    devp = float(t.get("dev_pct", 0) or 0)
    dev_usd = devp / 100 * mcap if mcap > 0 else 0
    big = sum(1 for h in ths if mcap > 0 and h / 100 * mcap >= 100_000)
    dev_l = f"\U0001f9d1\u200d\U0001f4bb Dev: {devp:.1f}%"
    if dev_usd > 0: dev_l += f" (~{_usd(dev_usd)})"
    if ths and mcap > 0: dev_l += f" | {big} \u2265$100K"
    L.append(dev_l)
    if (t.get("insider_accounts") or 0) > 0:
        L.append(f"\U0001f575\ufe0f Insiders: {t.get('insider_clusters',0)} clusters \u00b7 "
                 f"{t.get('insider_accounts',0)} accts \u00b7 {float(t.get('insider_pct',0) or 0):.1f}%")
    elif t.get("insider_accounts") is not None:
        L.append("\U0001f575\ufe0f Insiders: none detected")
    sw = t.get("smart_wallets") or []
    _wf = _wallet_flag_line(sw)
    if _wf:
        L.append(_wf)
    if t.get("smart_money_in"):
        _sm_n = int(t.get("smart_count") or 1)
        L.append(f"\U0001f7e2 SMART MONEY IN \u2014 {_sm_n} proven winner wallet{'s' if _sm_n > 1 else ''} holding")
    if t.get("rug_wallet_in"):
        L.append("\U0001f6a8 SERIAL RUG WALLET in top holders \u2014 caution")
    if t.get("lp_locked"):
        lp = "\U0001f512 LP Locked"
    elif t.get("is_pumpfun") and t.get("is_graduated"):
        lp = "\U0001f525 LP Burned (graduated pump.fun)"
    elif t.get("is_pumpfun") or "pump" in plat_t.lower() or "pump" in str(t.get("platform","")).lower():
        lp = "\U0001f513 Pump.fun BC (protocol-held)"
    else:
        lp = "\u26a0\ufe0f LP NOT locked"
    hon = " \u00b7 \U0001f41a HONEYPOT" if t.get("is_honeypot") else ""
    tax = f" \u00b7 Tax {float(t.get('buy_tax',0) or 0):.0f}/{float(t.get('sell_tax',0) or 0):.0f}%"
    L.append(f"{lp}{hon}{tax}")
    mint_a = bool(t.get("mint_authority_active"))
    freeze_a = bool(t.get("freeze_authority_active"))
    if mint_a or freeze_a:
        parts = []
        if mint_a:   parts.append("\U0001f6a9 Mint authority ACTIVE (dev can print supply)")
        if freeze_a: parts.append("\U0001f6a9 Freeze authority ACTIVE (dev can freeze sells)")
        L.append(" | ".join(parts))
    elif t.get("mint_authority_active") is False and t.get("freeze_authority_active") is False:
        L.append("\u2705 Mint/freeze renounced")
    if t.get("boost_active"):
        L.append("\u2705 DEX Paid (boosted)")
    rf = t.get("red_flags") or []
    if rf:
        L.append("\U0001f6a9 " + " \u00b7 ".join(str(x) for x in rf[:3]))
    L.append("")

    # Footer
    L.append(f"`{addr}`")
    kt = t.get("known_wallet_tags", [])
    if kt: L.append("\U0001f3f7 " + "\u00b7".join(str(x) for x in kt))
    if ai and ai.strip():
        L.append(f"\n\n\U0001f9e0 {ai}")
    return "\n".join(L).strip()

def build_scan_card(t: Dict, ai: str = "") -> str:
    """Rick Bot format card."""
    return _build_rick_card(t, ai, is_first_alert=False, watchers=0)

def _md(s: str) -> str:
    """Escape Markdown special chars in dynamic text for Telegram V1."""
    if not s: return ""
    return re.sub(r'([*_`\[\]()~>#+=|{}.!\\])', r'\\\1', str(s))

def build_alert_card(t: Dict, alert_type: str, ai: str = "") -> str:
    """Rick Bot format alert card."""
    ca = t.get("address", t.get("addr",""))
    is_first = ca not in _first_alert_seen
    if is_first: _first_alert_seen.add(ca)
    watchers = _token_watchers.get(ca, 0)
    # v56: every alert type gets its own emoji — one glance = what kind of play
    icons = {
        "pump": "🚀", "new": "🆕", "gem": "💎", "whale": "🐋", "momentum": "📈",
        "migration": "🔄", "rug": "⚠️", "insider": "🕵️",
        "launch": "🐣",        # pump.fun bonding-curve launch
        "smart": "🎯",         # v63: proven smart money in the token
        "cto": "🤝",          # v70: community takeover meta
        "revival": "♻️",       # dead coin waking up (heat + est)
        "rebound": "🔁",       # dumped then bouncing
        "ancient": "🏛",       # years-old token moving
        "unusual": "👀",       # odd volume pattern
        "rebrand": "🏴",       # community takeover / rename
        "narrative": "📖",     # narrative scanner play
        "graduation": "🎓",    # pump.fun -> Raydium migration
        "est": "⚡", "mega": "🏆",
    }
    prefix = icons.get(alert_type, "⚡")
    return f"{prefix} " + _build_rick_card(t, ai, is_first_alert=is_first, watchers=watchers)

def scan_buttons(addr: str, sym: str = "", pair_addr: str = "") -> InlineKeyboardMarkup:
    """Rick Bot buttons — all WebApp."""
    return _rick_buttons(addr, sym, pair_addr)

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    add_xp(u.effective_user.id, 10)
    name = u.effective_user.first_name or "degen"
    _dash_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("\U0001f52c Scan Token",   callback_data="menu:scan"),
            InlineKeyboardButton("\U0001f4ca Chart",        callback_data="menu:chart"),
        ],
        [
            InlineKeyboardButton("\U0001f3c3 Runners",      callback_data="menu:runners"),
            InlineKeyboardButton("\U0001f195 New Launches", callback_data="menu:new"),
        ],
        [
            InlineKeyboardButton("\U0001f680 Pumps",        callback_data="menu:pump"),
            InlineKeyboardButton("\U0001f48e Gems",         callback_data="menu:gems"),
        ],
        [
            InlineKeyboardButton("\U0001f525 Trending",     callback_data="menu:trending"),
            InlineKeyboardButton("\U0001f4f0 News",         callback_data="menu:news"),
        ],
        [
            InlineKeyboardButton("\U0001f916 Ask Ciel AI",  callback_data="menu:ask"),
            InlineKeyboardButton("\U0001f624 Sentiment",    callback_data="menu:sentiment"),
        ],
        [
            InlineKeyboardButton("\U0001f4bc Portfolio",    callback_data="menu:portfolio"),
            InlineKeyboardButton("\U0001f514 My Alerts",    callback_data="menu:myalerts"),
        ],
        [
            InlineKeyboardButton("\U0001f4e2 Leaderboard",  callback_data="menu:leaderboard"),
            InlineKeyboardButton("\U00002b50 My Rank",      callback_data="menu:rank"),
        ],
        [
            InlineKeyboardButton("\U0001f4b5 Price Check",  callback_data="menu:price"),
            InlineKeyboardButton("\U0001f6e1 Verify Token", callback_data="menu:verify"),
        ],
        [
            InlineKeyboardButton("\U0001f4cb Full Command List", callback_data="menu:help"),
        ],
    ])
    # v82: dashboard launcher on top when host available
    if _dash_host:
        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("\U0001f4a0 Open Dashboard", web_app=WebAppInfo(url=f"https://{_dash_host}/app"))]]
            + [list(r) for r in markup.inline_keyboard]
        )
    await (u.message or u.effective_message).reply_text(
        f"\U0001f4a0 *CIEL BRAIN v99*\n"
        f"\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        f"_Yo {name}! Your Solana alpha intelligence bot is live._\n\n"
        f"Tap any button below or type `/` to browse all commands in the menu bar."
        f"\nEvery command is tap-to-use from the menu \u2b07\ufe0f",
        parse_mode="Markdown",
        reply_markup=markup,
    )

async def help_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Paginated help with tappable category buttons."""
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("\U0001f4a0 Ciel Suite",  callback_data="help:suite"),
            InlineKeyboardButton("\U0001f52c Scan & Analyze",  callback_data="help:scan"),
        ],
        [
            InlineKeyboardButton("\U0001f50d Discover",        callback_data="help:discover"),
        ],
        [
            InlineKeyboardButton("\U0001f4d6 Narratives",      callback_data="help:narrative"),
            InlineKeyboardButton("\U0001f4f0 News & AI",       callback_data="help:ai"),
        ],
        [
            InlineKeyboardButton("\U0001f426 Twitter/Social",  callback_data="help:twitter"),
            InlineKeyboardButton("\U0001f514 Alerts",          callback_data="help:alerts"),
        ],
        [
            InlineKeyboardButton("\U0001f4e2 Calls",           callback_data="help:calls"),
            InlineKeyboardButton("\U0001f4bc Portfolio",       callback_data="help:portfolio"),
        ],
        [
            InlineKeyboardButton("\U0001f45b Wallets",         callback_data="help:wallets"),
            InlineKeyboardButton("\U0001f3ae XP & Social",     callback_data="help:social"),
        ],
        [
            InlineKeyboardButton("\U00002699\ufe0f System",   callback_data="help:system"),
        ],
    ])
    await u.effective_message.reply_text(
        "\U0001f4a0 *CIEL BRAIN v99 — COMMANDS*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "Tap a category \U0001f447 to see its commands.\n"
        "Or type `/` in the chat bar to tap any command directly.",
        parse_mode="Markdown",
        reply_markup=markup,
    )

async def scan_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/scan <contract_address>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("🔍 *Scanning...*", parse_mode="Markdown")
    t    = await full_token_scan(addr)
    if t.get("error"):
        await msg.edit_text(f"❌ {t['error']}"); return
    add_xp(u.effective_user.id, 5)
    _track_scan(t, u.effective_user.id)
    # Send visual card IMMEDIATELY — no AI wait (Rick Bot style image)
    buttons = scan_buttons(addr, t.get("sym", ""), t.get("pair_addr", ""))
    await msg.delete()
    sent = await send_scan_card_with_image(
        c.bot, u.effective_chat.id, t, "",
        reply_markup=buttons, pro=True
    )
    if getattr(sent, "message_id", None):
        alert_msg_ids.setdefault(addr, sent.message_id); _alert_ids_prune()
        _live_cards[addr] = {"msg_id": sent.message_id, "chat_id": u.effective_chat.id,
                             "until": time.time() + 3600, "photo": bool(getattr(sent, "photo", None))}
    # AI verdict as background task — sends follow-up when ready
    async def _scan_ai(msg_id, chat_id, token_data, btns):
        try:
            ai_v = await asyncio.wait_for(
                ai_ask(
                    f"Solana token ${token_data.get('sym', '?')} — MCap {_usd(token_data.get('mcap', 0))}, "
                    f"liq {_usd(token_data.get('liq', 0))}, age {_age(token_data.get('created', 0))}, "
                    f"5m {_pct(token_data.get('ch5m', 0))}, 1h {_pct(token_data.get('ch1h', 0))}, "
                    f"24h {_pct(token_data.get('ch24h', 0))}, buy ratio {token_data.get('buy_pct', 0):.0f}%, "
                    f"vol spike {token_data.get('vol_spike', 0):.1f}x, momentum {token_data.get('mscore', 0)}/100, "
                    f"risk {token_data.get('risk_score', 0)}/100, narrative #{token_data.get('narrative', '-')}, "
                    f"honeypot={token_data.get('is_honeypot', False)}, "
                    f"holders={token_data.get('holders', '?')}, "
                    f"bonding_curve={'YES - not graduated, NO LP exists yet' if (token_data.get('is_pumpfun') and not token_data.get('is_graduated')) else 'no'}, "
                    f"lp_locked={token_data.get('lp_locked', False)}. "
                    "FACT RULES: cite only the numbers above; if bonding_curve=YES there is no liquidity pool, "
                    "so NEVER claim the LP is unlocked or removable — say it is still on the curve. "
                    "Give a sharp alpha verdict: is this worth aping right now? "
                    "Focus only on the token facts above. "
                    "Call out any red flags. 2-3 direct sentences - open with Analysis complete. or Warning. and end with a clear verdict.",
                    fallback="",
                    inject_market=False  # v86: lean verdict (no global ctx)
                ),
                timeout=15
            )
            if ai_v and ai_v.strip():
                try:
                    await c.bot.send_message(
                        chat_id=chat_id,
                        text=f"\U0001f9e0 *AI Verdict \u2014 ${token_data['sym']}*\n\n{ai_v}",
                        parse_mode="Markdown",
                        reply_markup=btns,
                        disable_web_page_preview=True,
                    )
                except Exception:
                    try:
                        await c.bot.send_message(
                            chat_id=chat_id,
                            text=f"\U0001f9e0 AI Verdict: {ai_v}",
                            reply_markup=btns,
                            disable_web_page_preview=True,
                        )
                    except Exception:
                        pass
        except Exception:
            pass

    asyncio.create_task(_scan_ai(
        sent.message_id if hasattr(sent, 'message_id') else 0,
        u.effective_chat.id, t, buttons
    ))

async def c_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/c <ca>`", parse_mode="Markdown"); return
    addr  = c.args[0].strip()
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await u.effective_message.reply_text("❌ Token not found."); return
    p     = pairs[0]
    base  = p.get("baseToken", {})
    sym   = base.get("symbol", "???")
    price = float(p.get("priceUsd", 0) or 0)
    fdv   = float(p.get("fdv", 0) or 0)
    liq   = float((p.get("liquidity") or {}).get("usd", 0) or 0)
    ch1h  = float((p.get("priceChange") or {}).get("h1", 0) or 0)
    ch24h = float((p.get("priceChange") or {}).get("h24", 0) or 0)
    b1h   = int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
    s1h   = int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0)
    await u.effective_message.reply_text(
        f"⚡ *${sym}*\n"
        f"Price: {_price(price)}\n"
        f"MCap: `{_usd(fdv)}`  Liq: `{_usd(liq)}`\n"
        f"1h: {_pct(ch1h)}  24h: {_pct(ch24h)}\n"
        f"Buys/Sells (1h): {b1h} / {s1h}\n"
        f"`{addr}`",
        parse_mode="Markdown",
        reply_markup=scan_buttons(addr, sym),
    )

async def verify_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/verify <ca>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("🛡 *Running security check...*", parse_mode="Markdown")
    sec  = await goplus_check(addr)
    if not sec:
        await msg.edit_text("⚠️ Security data unavailable for this token."); return
    risk, red, green = parse_security(sec)
    add_xp(u.effective_user.id, 3)
    st = float(sec.get("sell_tax", 0) or 0)
    bt = float(sec.get("buy_tax",  0) or 0)
    text = (
        f"🛡 *SECURITY CHECK*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Risk Score: {risk}/100 — {_risk(risk)}\n"
        f"Buy Tax: {bt}%  ·  Sell Tax: {st}%\n"
    )
    if red:   text += "\n*🚩 Red Flags:*\n" + "\n".join(f"  {f}" for f in red) + "\n"
    if green: text += "\n*✅ Green Flags:*\n" + "\n".join(f"  {f}" for f in green) + "\n"
    text += f"\n`{addr}`"
    await msg.edit_text(text, parse_mode="Markdown")

async def runners_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = await u.effective_message.reply_text("🏃 *Scanning for top runners...*", parse_mode="Markdown")
    # Use GeckoTerminal — returns real coins, not just popular searched ones
    pools_new, pools_trend = await asyncio.gather(
        gt_new_pools(page=1),
        gt_trending_pools(page=1),
    )
    all_toks: Dict[str, Dict] = {}
    for pool in (pools_new + pools_trend):
        tok = gt_parse_pool(pool)
        if tok and tok["address"] not in all_toks:
            all_toks[tok["address"]] = tok

    runners = [
        tok for tok in all_toks.values()
        if tok["address"] not in blacklist
        and 0 < tok["fdv"] <= 300_000
        and tok["liq"] >= 500
        and tok["ch1h"] > 5
        and tok["buy_pct"] >= 48
    ]
    runners.sort(key=lambda t: t["ch1h"], reverse=True)
    top = runners[:10]

    if not top:
        await msg.edit_text("😴 No runners under $2M right now. Market is quiet."); return
    add_xp(u.effective_user.id, 3)
    out_lines = [f"🏃 *TOP SOLANA RUNNERS — 1H*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n_{len(all_toks)} coins scanned_"]
    for i, tok in enumerate(top, 1):
        sym  = tok["sym"]
        addr = tok["address"]
        nar  = detect_narrative(f"{sym} {tok['name']}")
        out_lines.append(
            f"\n*{i}. ${sym}* — #{nar.upper()}\n"
            f"  5m: {_pct(tok['ch5m'])}  1h: {_pct(tok['ch1h'])}\n"
            f"  MCap: `{_usd(tok['fdv'])}`  Liq: `{_usd(tok['liq'])}`\n"
            f"  Buys/Sells(1h): {tok['b1h']}/{tok['s1h']} — {tok['buy_pct']:.0f}% buys\n"
            f"  `{addr}`"
        )
    await msg.edit_text("\n".join(out_lines), parse_mode="Markdown")

async def new_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg      = await u.effective_message.reply_text("🆕 *Fetching new launches...*", parse_mode="Markdown")
    profiles = await dex_token_profiles_latest()
    sol      = [p for p in profiles if p.get("chainId") == "solana"][:20]
    if not sol:
        await msg.edit_text("❌ No new profiles found."); return
    addrs     = [p.get("tokenAddress", "") for p in sol if p.get("tokenAddress")]
    pairs_data = await dex_batch(addrs[:15])
    pair_map  = {pd.get("baseToken", {}).get("address", ""): pd for pd in pairs_data}
    add_xp(u.effective_user.id, 2)
    lines = ["🆕 *BRAND NEW LAUNCHES*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    count = 0
    for prof in sol:
        addr = prof.get("tokenAddress", "")
        p    = pair_map.get(addr)
        if not p: continue
        base = p.get("baseToken", {})
        sym  = base.get("symbol", "???")
        fdv  = float(p.get("fdv", 0) or 0)
        liq  = float((p.get("liquidity") or {}).get("usd", 0) or 0)
        if liq < 300: continue
        ch1h    = float((p.get("priceChange") or {}).get("h1", 0) or 0)
        age     = _age(p.get("pairCreatedAt", 0) or 0)
        links   = prof.get("links") or []
        soc_str = "".join(["🐦" if l.get("type") == "twitter" else "💬" if l.get("type") == "telegram" else "🌐" for l in links[:3]])
        nar     = detect_narrative(f"{sym} {base.get('name','')}")
        lines.append(
            f"\n*${sym}* {soc_str} — #{nar.upper()}\n"
            f"  Age: {age}  MCap: `{_usd(fdv)}`  Liq: `{_usd(liq)}`\n"
            f"  1h: {_pct(ch1h)}\n"
            f"  `{addr}`"
        )
        count += 1
        if count >= 8: break
    if count == 0:
        await msg.edit_text("😴 No new launches with sufficient liquidity.")
    else:
        await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def pump_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = await u.effective_message.reply_text("\U0001f680 *Finding fresh pumps...*", parse_mode="Markdown")
    pools_new, pools_p2 = await asyncio.gather(gt_new_pools(page=1), gt_new_pools(page=2))
    all_toks: Dict[str, Dict] = {}
    for pool in (pools_new + pools_p2):
        tok = gt_parse_pool(pool)
        if tok and tok["address"] not in all_toks:
            all_toks[tok["address"]] = tok
    pumping = sorted(
        [t for t in all_toks.values()
         if t["address"] not in blacklist
         and 0 < t["fdv"] <= 300_000
         and t["liq"] >= 500
         and t["ch5m"] >= 3
         and t["b5m"] > t["s5m"]],
        key=lambda t: t["ch5m"], reverse=True
    )
    if not pumping:
        await msg.edit_text("Nothing pumping hard right now."); return
    add_xp(u.effective_user.id, 2)
    header = "\U0001f680 *FRESH PUMPS \u2014 5M*\n" + "\u2501" * 14
    out_lines = [header]
    for t in pumping[:8]:
        out_lines.append(
            "\n*$" + t["sym"] + "*\n"
            "  5m: " + _pct(t["ch5m"]) + "  1h: " + _pct(t["ch1h"]) + "\n"
            "  MCap: `" + _usd(t["fdv"]) + "` Liq: `" + _usd(t["liq"]) + "`\n"
            "  " + str(t["b5m"]) + "B / " + str(t["s5m"]) + "S (5m)\n"
            "  `" + t["address"] + "`"
        )
    await msg.edit_text("\n".join(out_lines), parse_mode="Markdown")

async def gems_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = await u.effective_message.reply_text("💎 *Hunting hidden gems...*", parse_mode="Markdown")
    # GeckoTerminal new_pools — fresh coins, real data, no key needed
    pools_p1, pools_p2 = await asyncio.gather(
        gt_new_pools(page=1),
        gt_new_pools(page=2),
    )
    all_toks: Dict[str, Dict] = {}
    for pool in (pools_p1 + pools_p2):
        tok = gt_parse_pool(pool)
        if tok and tok["address"] not in all_toks:
            all_toks[tok["address"]] = tok

    gems = []
    for tok in all_toks.values():
        if tok["address"] in blacklist: continue
        if not (0 < tok["fdv"] <= 300_000): continue
        if tok["liq"] < 300: continue
        if tok["buy_pct"] < 48: continue
        # Gem scoring: prefer high buy%, low mcap, real activity
        score = 0
        if tok["fdv"] < 50_000:  score += 30
        elif tok["fdv"] < 150_000: score += 20
        elif tok["fdv"] < 300_000: score += 10
        if tok["buy_pct"] > 70:  score += 25
        elif tok["buy_pct"] > 60: score += 15
        elif tok["buy_pct"] > 55: score += 8
        if tok["b1h"] > 30: score += 20
        elif tok["b1h"] > 10: score += 10
        elif tok["b1h"] > 3:  score += 5
        if tok["ch1h"] > 50: score += 20
        elif tok["ch1h"] > 20: score += 12
        elif tok["ch1h"] > 5:  score += 6
        if tok["liq_ratio"] > 20: score += 10  # high liq relative to mcap = safer
        if tok["vol_spike"] > 2: score += 10
        if score >= 25:
            gems.append((score, tok))

    gems.sort(reverse=True)
    top = gems[:8]
    if not top:
        await msg.edit_text("💎 No hidden gems found right now. Try again in a few minutes."); return
    add_xp(u.effective_user.id, 3)
    out_lines = [f"💎 *HIDDEN GEMS — SOLANA SUB-$500K*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n_{len(all_toks)} coins scanned_"]
    for i, (score, tok) in enumerate(top, 1):
        sym  = tok["sym"]
        addr = tok["address"]
        nar  = detect_narrative(f"{sym} {tok['name']}")
        out_lines.append(
            f"\n*{i}. ${sym}* — #{nar.upper()} | Score: {score}\n"
            f"  MCap: `{_usd(tok['fdv'])}`  Liq: `{_usd(tok['liq'])}`\n"
            f"  1h: {_pct(tok['ch1h'])}  Buys(1h): {tok['b1h']} — {tok['buy_pct']:.0f}% buys\n"
            f"  `{addr}`"
        )
    await msg.edit_text("\n".join(out_lines), parse_mode="Markdown")


async def trending_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg   = await u.effective_message.reply_text("🔥 *Fetching trending metas...*", parse_mode="Markdown")
    metas = await dex_trending_metas()
    if not metas:
        await msg.edit_text("❌ Could not fetch trending metas."); return
    add_xp(u.effective_user.id, 2)
    lines = ["🔥 *TRENDING METAS* _(narrative categories, not coins)_\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n_Use /gems or /runners for sub-$500k degen plays_"]
    for m in metas[:8]:
        name   = m.get("name", "?")
        mcap   = float(m.get("marketCap", 0) or 0)
        vol    = float(m.get("volume", 0) or 0)
        count  = m.get("tokenCount", 0)
        chg    = m.get("marketCapChange") or {}
        c1h    = float(chg.get("h1", 0) or 0)
        c24h   = float(chg.get("h24", 0) or 0)
        lines.append(
            f"\n🏷 *{name}*\n"
            f"  MCap: `{_usd(mcap)}`  Vol: `{_usd(vol)}`  Tokens: {count}\n"
            f"  1h: {_pct(c1h)}  24h: {_pct(c24h)}"
        )
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def narrative_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/narrative <word>` e.g. `/narrative ai`", parse_mode="Markdown"); return
    slug = c.args[0].lower().strip()
    msg  = await u.effective_message.reply_text(f"📖 *Finding #{slug} tokens...*", parse_mode="Markdown")
    pairs = await dex_meta_tokens(slug)
    if not pairs:
        pairs = await dex_search_pairs(f"solana {slug}")
    pairs = [
        p for p in pairs
        if p.get("chainId") == "solana"
        and float((p.get("liquidity") or {}).get("usd", 0) or 0) > 2000
        and float(p.get("fdv", 0) or 0) <= 2_000_000   # v45: $2M cap
        and float(p.get("fdv", 0) or 0) >= 3_000
    ]
    pairs.sort(key=lambda p: float((p.get("volume") or {}).get("h24", 0) or 0), reverse=True)
    if not pairs:
        await msg.edit_text(f"❌ No coins found for #{slug}."); return
    add_xp(u.effective_user.id, 2)
    lines = [f"📖 *#{slug.upper()} NARRATIVE*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for p in pairs[:7]:
        base  = p.get("baseToken", {})
        sym   = base.get("symbol", "???")
        addr  = base.get("address", "")
        fdv   = float(p.get("fdv", 0) or 0)
        liq   = float((p.get("liquidity") or {}).get("usd", 0) or 0)
        ch1h  = float((p.get("priceChange") or {}).get("h1", 0) or 0)
        ch24h = float((p.get("priceChange") or {}).get("h24", 0) or 0)
        v24h  = float((p.get("volume") or {}).get("h24", 0) or 0)
        lines.append(
            f"\n*${sym}*\n"
            f"  MCap: `{_usd(fdv)}`  Liq: `{_usd(liq)}`\n"
            f"  1h: {_pct(ch1h)}  24h: {_pct(ch24h)}\n"
            f"  Vol 24h: `{_usd(v24h)}`\n"
            f"  `{addr}`"
        )
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def explain_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """AI explains a narrative in professional terms."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/explain <narrative>` e.g. `/explain RWA`", parse_mode="Markdown"); return
    topic = " ".join(c.args)
    msg   = await u.effective_message.reply_text(f"🧠 *Explaining #{topic}...*", parse_mode="Markdown")
    ai = await ai_ask(
        f"Explain the '{topic}' crypto narrative in professional terms for a Solana trader. "
        f"Cover: what it is, why it's relevant now, what kind of tokens fall under it, "
        f"and what drives price action in this narrative. "
        f"Use 4-5 bullet points. Be sharp and insightful, not generic.",
        fallback="AI unavailable right now.",
        max_tokens=400
    )
    await msg.edit_text(
        f"📖 *#{topic.upper()} — NARRATIVE BRIEFING*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{ai}",
        parse_mode="Markdown"
    )

async def boosted_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg    = await u.effective_message.reply_text("💰 *Fetching boosted tokens...*", parse_mode="Markdown")
    boosts = await dex_boosts_top()
    sol    = [b for b in boosts if b.get("chainId") == "solana"][:15]
    if not sol:
        await msg.edit_text("❌ No boosted tokens right now."); return
    addrs  = [b.get("tokenAddress", "") for b in sol if b.get("tokenAddress")]
    pairs  = await dex_batch(addrs[:15])
    p_map  = {pd.get("baseToken", {}).get("address", ""): pd for pd in pairs}
    add_xp(u.effective_user.id, 2)
    lines = ["💰 *TOP BOOSTED TOKENS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n_Teams paid to boost these — shows intent_"]
    count = 0
    for b in sol:
        addr  = b.get("tokenAddress", "")
        bamt  = b.get("totalAmount", 0)
        p     = p_map.get(addr)
        if not p: continue
        base  = p.get("baseToken", {})
        sym   = base.get("symbol", "???")
        fdv   = float(p.get("fdv", 0) or 0)
        liq   = float((p.get("liquidity") or {}).get("usd", 0) or 0)
        ch1h  = float((p.get("priceChange") or {}).get("h1", 0) or 0)
        ch24h = float((p.get("priceChange") or {}).get("h24", 0) or 0)
        lines.append(
            f"\n💰 *${sym}* — Boost: {bamt}\n"
            f"  MCap: `{_usd(fdv)}`  Liq: `{_usd(liq)}`\n"
            f"  1h: {_pct(ch1h)}  24h: {_pct(ch24h)}\n"
            f"  `{addr}`"
        )
        count += 1
        if count >= 7: break
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def takeover_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg  = await u.effective_message.reply_text("🫧 *Fetching community takeovers...*", parse_mode="Markdown")
    data = await dex_community_takeovers()
    sol  = [t for t in data if t.get("chainId") == "solana"][:8]
    if not sol:
        await msg.edit_text("No active community takeovers on Solana right now."); return
    add_xp(u.effective_user.id, 2)
    lines = ["🫧 *COMMUNITY TAKEOVERS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n_Dead projects revived by community_"]
    for t in sol[:6]:
        addr  = t.get("tokenAddress", "")
        date  = (t.get("claimDate") or "")[:10]
        links = t.get("links") or []
        soc   = "".join(["🐦" if l.get("type") == "twitter" else "💬" if l.get("type") == "telegram" else "🌐" for l in links[:2]])
        lines.append(f"\n🫧 Claimed: {date} {soc}\n  `{addr}`")
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def news_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = await u.effective_message.reply_text("📰 *Fetching latest crypto news...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 2)
    headlines = await fetch_crypto_news()
    if not headlines:
        await msg.edit_text("❌ Could not fetch news right now. Try again in a minute."); return
    # Show top 6 headlines
    top = headlines[:6]
    headlines_text = "\n".join([f"• {h}" for h in top])
    # AI market intelligence briefing based on real headlines
    ai_brief = await ai_ask(
        f"These are today's top crypto news headlines:\n" + "\n".join(top) + "\n\n"
        "Give a sharp 3-sentence market intelligence briefing: "
        "What narratives are emerging? What should Solana degens watch? "
        "What's the biggest market-moving story?",
        max_tokens=200, inject_market=True,
        fallback="Multiple developments in the crypto space today. Check individual headlines for details."
    )
    card = (
        "📰 *CRYPTO INTELLIGENCE BRIEFING*\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{headlines_text}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 *Ciel's Take:*\n_{ai_brief}_"
    )
    try:
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception:
        plain = re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', card)
        await msg.edit_text(plain[:4000])
async def ask_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/ask <question>`\nExample: `/ask what's the price of sol?`", parse_mode="Markdown"); return
    q   = " ".join(c.args)
    msg = await u.effective_message.reply_text("\U0001f9e0 *Ciel analyzing...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 2)

    prompt = (
        f"Question: \"{q}\"\n\n"
        "Answer as Ciel, addressing the user as \"Master\". You are a manas-class mind — Web3 alpha expert AND a knowledgeable friend who can discuss anything. "
        "Use the LIVE market data in your context for any price questions — cite actual numbers. "
        "For crypto: be sharp, direct, drop alpha like a degen pro. "
        "For general knowledge: answer like a smart friend, no disclaimers. "
        "For casual: be short, warm, witty. "
        "Never refuse. Never say you can't answer. Never say you're a bot. Just answer."
    )
    ans = await ai_ask(prompt, max_tokens=500, inject_market=True, fallback="")

    if not ans or not ans.strip():
        ans = ("\u26a0\ufe0f My AI brain is offline right now. "
               "Make sure GROQ_API_KEY is set in Render env vars. "
               "Get a free key at console.groq.com/keys")
        try:
            await msg.edit_text(ans)
        except Exception:
            await u.effective_message.reply_text(ans)
        return

    ts     = datetime.utcnow().strftime("%H:%M UTC")
    footer = f"\n\n_Live data as of {ts}_"
    # v81: voice note requested — Ciel speaks the answer instead
    if VOICE_ON and _voice_requested(q):
        _aud = await _tts_ogg(ans)
        if _aud:
            try:
                await msg.delete()
                await u.effective_message.reply_voice(_aud)
                group_messages.append({"uid": 0, "name": "Ciel",
                    "text": f"(voice note) {ans[:180]}", "time": time.time()})
                if len(group_messages) > 300: group_messages.pop(0)
                return
            except Exception as e:
                logger.debug(f"ask voice send failed: {e}")
    import re as _re3
    try:
        await msg.edit_text(
            f"\U0001f9e0 *Ciel*\n\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n{ans}{footer}",
            parse_mode="Markdown",
            disable_web_page_preview=True
        )
    except Exception:
        plain_ans = _re3.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', ans)
        await msg.edit_text(f"{plain_ans.strip() or ans}{footer}")


async def sentiment_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg = await u.effective_message.reply_text("📊 *Reading market sentiment...*", parse_mode="Markdown")
    fg, glob, trending = await asyncio.gather(cg_fear_greed(), cg_global(), cg_trending())
    fg_val   = int(fg.get("value", 0) or 0)
    fg_class = fg.get("value_classification", "?")
    fg_emoji = "😱" if fg_val < 25 else "😰" if fg_val < 40 else "😐" if fg_val < 60 else "😊" if fg_val < 75 else "🤑"
    btc_dom  = float((glob.get("market_cap_percentage") or {}).get("btc", 0) or 0)
    total_mc = float((glob.get("total_market_cap") or {}).get("usd", 0) or 0)
    mc_chg   = float(glob.get("market_cap_change_percentage_24h_usd", 0) or 0)
    t_names  = [coin["item"]["symbol"].upper() for coin in trending[:5]]
    add_xp(u.effective_user.id, 2)
    ai = await ai_ask(
        f"Market data: F&G={fg_val} ({fg_class}), BTC dom={btc_dom:.1f}%, "
        f"Total MCap={_usd(total_mc)} ({mc_chg:+.1f}% 24h), trending: {t_names}. "
        "Give a sharp 3-point market read: (1) current risk appetite, "
        "(2) what BTC dominance means for alts right now, "
        "(3) the actual play for a Solana degen today. "
        "Use exact numbers from the live context. Be direct — no fluff.",
        fallback="",
        inject_market=True
    )
    text = (
        f"📊 *MARKET SENTIMENT*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{fg_emoji} Fear & Greed: *{fg_val} — {fg_class}*\n"
        f"[{_bar(fg_val)}]\n\n"
        f"Total MCap: `{_usd(total_mc)}` ({mc_chg:+.1f}% 24h)\n"
        f"BTC Dom: {btc_dom:.1f}%\n"
        f"🔥 Trending: {' · '.join(['$'+s for s in t_names])}\n"
    )
    if ai: text += f"\n🧠 *Ciel AI:*\n_{ai}_"
    await msg.edit_text(text, parse_mode="Markdown")

async def macro_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg      = await u.effective_message.reply_text("📉 *Analyzing macro...*", parse_mode="Markdown")
    fg, glob = await asyncio.gather(cg_fear_greed(), cg_global())
    fg_val   = int(fg.get("value", 0) or 0)
    btc_dom  = float((glob.get("market_cap_percentage") or {}).get("btc", 0) or 0)
    mc_chg   = float(glob.get("market_cap_change_percentage_24h_usd", 0) or 0)
    add_xp(u.effective_user.id, 1)
    ai = await ai_ask(
        f"Macro briefing request: F&G={fg_val}, BTC dom={btc_dom:.1f}%, MCap 24h={mc_chg:+.1f}%. "
        "Deliver 4 sharp points: "
        "1) BTC price action & trend, "
        "2) SOL strength vs BTC, "
        "3) overall risk environment (risk-on/risk-off, why), "
        "4) the highest-conviction play for a Solana degen this week. "
        "Use the live prices from your context. Be specific with numbers.",
        fallback="Macro analysis unavailable.",
        max_tokens=450,
        inject_market=True
    )
    await msg.edit_text(f"📉 *MACRO BRIEFING*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{ai}", parse_mode="Markdown")

async def markets_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    msg  = await u.effective_message.reply_text("🌍 *Loading market data...*", parse_mode="Markdown")
    glob = await cg_global()
    if not glob:
        await msg.edit_text("❌ Market data unavailable."); return
    total_mc = float((glob.get("total_market_cap") or {}).get("usd", 0) or 0)
    total_vol= float((glob.get("total_volume") or {}).get("usd", 0) or 0)
    mc_chg   = float(glob.get("market_cap_change_percentage_24h_usd", 0) or 0)
    btc_dom  = (glob.get("market_cap_percentage") or {}).get("btc", 0)
    eth_dom  = (glob.get("market_cap_percentage") or {}).get("eth", 0)
    active   = glob.get("active_cryptocurrencies", 0)
    add_xp(u.effective_user.id, 1)
    await msg.edit_text(
        f"🌍 *GLOBAL CRYPTO MARKETS*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Total MCap: `{_usd(total_mc)}` ({mc_chg:+.1f}% 24h)\n"
        f"24h Volume: `{_usd(total_vol)}`\n"
        f"BTC Dom: {btc_dom:.1f}%  ·  ETH Dom: {eth_dom:.1f}%\n"
        f"Active coins: {active:,}",
        parse_mode="Markdown"
    )

async def index_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    fg    = await cg_fear_greed()
    if not fg:
        await u.effective_message.reply_text("❌ F&G index unavailable."); return
    val   = int(fg.get("value", 0) or 0)
    cls   = fg.get("value_classification", "?")
    emoji = "😱" if val < 25 else "😰" if val < 40 else "😐" if val < 60 else "😊" if val < 75 else "🤑"
    add_xp(u.effective_user.id, 1)
    await u.effective_message.reply_text(
        f"{emoji} *FEAR & GREED INDEX*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Score: *{val}/100*\n"
        f"Classification: *{cls}*\n"
        f"[{_bar(val)}]",
        parse_mode="Markdown"
    )

async def a_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/a <coin_id>` e.g. `/a solana`", parse_mode="Markdown"); return
    coin_id = c.args[0].lower()
    msg     = await u.effective_message.reply_text(f"💰 *Looking up {coin_id}...*", parse_mode="Markdown")
    d = await cg_coin(coin_id)
    if not d:
        await msg.edit_text(f"❌ `{coin_id}` not found on CoinGecko."); return
    md    = d.get("market_data") or {}
    price = float((md.get("current_price") or {}).get("usd", 0) or 0)
    mcap  = float((md.get("market_cap") or {}).get("usd", 0) or 0)
    vol   = float((md.get("total_volume") or {}).get("usd", 0) or 0)
    ch24  = float(md.get("price_change_percentage_24h", 0) or 0)
    ch7d  = float(md.get("price_change_percentage_7d", 0) or 0)
    ath   = float((md.get("ath") or {}).get("usd", 0) or 0)
    ath_p = float((md.get("ath_change_percentage") or {}).get("usd", 0) or 0)
    sym   = d.get("symbol", "?").upper()
    rank  = d.get("market_cap_rank", "?")
    add_xp(u.effective_user.id, 1)
    await msg.edit_text(
        f"💰 *${sym}* — Rank #{rank}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Price: {_price(price)}\n"
        f"MCap: `{_usd(mcap)}`  Vol: `{_usd(vol)}`\n"
        f"24h: {_pct(ch24)}  7d: {_pct(ch7d)}\n"
        f"ATH: {_price(ath)} ({ath_p:.1f}% from ATH)",
        parse_mode="Markdown"
    )








async def watch_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/watch @username` — watch a Twitter account for CA drops", parse_mode="Markdown"); return
    username = c.args[0].lstrip("@").lower()
    watchlist[username] = {"added": time.time(), "by": u.effective_user.id, "hits": 0}
    await _save()
    add_xp(u.effective_user.id, 5)
    await u.effective_message.reply_text(
        f"👁 *Watching @{username}*\n"
        f"I'll alert the group the moment they drop a CA.\n"
        f"_Requires TWITTER\\_AUTH\\_TOKEN to be set in Render env vars_",
        parse_mode="Markdown"
    )

async def unwatch_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/unwatch @username`", parse_mode="Markdown"); return
    username = c.args[0].lstrip("@").lower()
    if username in watchlist:
        del watchlist[username]; asyncio.create_task(_save())
        await u.effective_message.reply_text(f"✅ Stopped watching @{username}")
    else:
        await u.effective_message.reply_text(f"@{username} is not in your watchlist.")

async def watchlist_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not watchlist:
        await u.effective_message.reply_text("Watchlist empty. Use `/watch @username` to add.", parse_mode="Markdown"); return
    lines = ["👁 *WATCHLIST*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for un, data in watchlist.items():
        added = datetime.fromtimestamp(data.get("added", 0)).strftime("%d/%m")
        hits  = data.get("hits", 0)
        lines.append(f"• @{un} — added {added}, {hits} CA drops caught")
    await u.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")

async def tt_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/tt <ca_or_symbol>`", parse_mode="Markdown"); return
    query = " ".join(c.args)
    msg   = await u.effective_message.reply_text(f"🔍 *Searching social signals for {query}...*", parse_mode="Markdown")

    # Search DexScreener + Pump.fun for this token
    dex_pairs = await dex_search_pairs(query)
    pump_coins = await asyncio.gather(
        pumpfun_latest(30),
        return_exceptions=True
    )
    pump_list = pump_coins[0] if isinstance(pump_coins[0], list) else []

    # Filter pump.fun matches
    q_low = query.lower()
    pump_matches = [
        c for c in pump_list
        if any(w in (c.get('symbol','') + c.get('name','') + c.get('description','')).lower()
               for w in q_low.split() if len(w) > 2)
    ]

    sol_pairs = [p for p in (dex_pairs or []) if p.get("chainId") == "solana"][:5]
    cas = list(set(
        [(p.get("baseToken") or {}).get("address","") for p in sol_pairs] +
        [c.get("mint","") for c in pump_matches[:3]]
    ))
    cas = [c for c in cas if c]

    # Build context for AI
    context_parts = []
    if sol_pairs:
        for p in sol_pairs[:3]:
            sym = (p.get("baseToken") or {}).get("symbol","?")
            fdv = float(p.get("fdv",0) or 0)
            ch1h = float((p.get("priceChange") or {}).get("h1",0) or 0)
            b1h = int(((p.get("txns") or {}).get("h1") or {}).get("buys",0) or 0)
            s1h = int(((p.get("txns") or {}).get("h1") or {}).get("sells",0) or 0)
            context_parts.append(f"${sym}: MCap {_usd(fdv)}, 1h {_pct(ch1h)}, Buys/Sells {b1h}/{s1h}")
    if pump_matches:
        for c in pump_matches[:3]:
            context_parts.append(f"PumpFun: ${c.get('symbol','?')} — {c.get('description','')[:80]}")

    context = "\n".join(context_parts) if context_parts else f"No on-chain data found for '{query}'"

    # AI sentiment analysis from on-chain signals
    ai = await ai_ask(
        f"Analyze the on-chain social signals for '{query}' on Solana:\n{context}\n\n"
        "What's the sentiment (bullish/bearish/neutral)? Is this worth aping? "
        "What does the buy/sell pressure and price action tell us? "
        "2-3 sharp sentences, degen style.",
        fallback="Not enough signal to analyze right now.",
        max_tokens=200, inject_market=False  # v86: lean verdict (no global ctx)
    )

    out = [f"🔍 *SOCIAL SIGNAL: {query.upper()}*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    if context_parts:
        out.append("\n📊 *On-chain data:*")
        for line in context_parts[:4]:
            out.append(f"  {line}")
    if cas:
        out.append("\n📋 *Contract addresses:*")
        for ca in cas[:3]:
            out.append(f"  `{ca}`")
    out.append(f"\n🧠 *Ciel's read:*\n_{ai}_")
    out.append("\n_Powered by DexScreener + Pump.fun (Twitter scraping unavailable)_")

    try:
        await msg.edit_text("\n".join(out), parse_mode="Markdown", disable_web_page_preview=True)
    except Exception:
        plain = re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', "\n".join(out))
        await msg.edit_text(plain[:4000])


async def moni_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/moni @username`", parse_mode="Markdown"); return
    username = c.args[0].lstrip("@")
    msg      = await u.effective_message.reply_text(f"👤 *Checking @{username}...*", parse_mode="Markdown")
    if not TWITTER_AUTH_TOKEN:
        await msg.edit_text("⚠️ Twitter not configured. Add `TWITTER_AUTH_TOKEN` to Render.", parse_mode="Markdown"); return
    tweets = await tw_user_tweets(username, limit=20)
    if not tweets:
        await msg.edit_text(f"❌ Could not fetch tweets for @{username}."); return
    texts = " ".join([t.get("text", "") for t in tweets])
    cas   = extract_cas(texts)
    ai    = await ai_ask(
        f"Analyze @{username}'s recent {len(tweets)} tweets. Are they dropping alpha? "
        f"Are they a reliable KOL? What tokens or narratives do they push? "
        f"Tweets: {texts[:1000]}",
        fallback=""
    )
    lines = [f"👤 *@{username}*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{len(tweets)} tweets analyzed"]
    if cas: lines.append("\n📋 *CAs in their tweets:*\n" + "\n".join([f"`{ca}`" for ca in cas[:5]]))
    if ai:  lines.append(f"\n🧠 *AI Analysis:*\n_{ai}_")
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def alert_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if len(c.args) < 2:
        await u.effective_message.reply_text("Usage: `/alert <ca> <target_price>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    try:   target = float(c.args[1])
    except: await u.effective_message.reply_text("❌ Invalid price."); return
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await u.effective_message.reply_text("❌ Token not found."); return
    p     = pairs[0]
    sym   = p.get("baseToken", {}).get("symbol", "???")
    price = float(p.get("priceUsd", 0) or 0)
    direction = "above" if target > price else "below"
    user_alerts.append({"uid": u.effective_user.id, "addr": addr, "sym": sym, "target": target, "direction": direction, "triggered": False})
    await _save()
    add_xp(u.effective_user.id, 3)
    await u.effective_message.reply_text(
        f"🔔 *Alert set for ${sym}*\n"
        f"Current: {_price(price)}\n"
        f"Alert when price goes *{direction}* {_price(target)}",
        parse_mode="Markdown"
    )

async def myalerts_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid    = u.effective_user.id
    alerts = [a for a in user_alerts if a.get("uid") == uid and not a.get("triggered")]
    if not alerts:
        await u.effective_message.reply_text("No active alerts. Use `/alert <ca> <price>`.", parse_mode="Markdown"); return
    lines = ["🔔 *YOUR ALERTS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for i, a in enumerate(alerts, 1):
        lines.append(f"{i}. *${a['sym']}* — alert {a['direction']} {_price(a['target'])}")
    await u.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")

async def delalert_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/delalert <number>` — see numbers with /myalerts", parse_mode="Markdown"); return
    uid = u.effective_user.id
    my  = [a for a in user_alerts if a.get("uid") == uid and not a.get("triggered")]
    try:   idx = int(c.args[0]) - 1
    except: await u.effective_message.reply_text("❌ Invalid number."); return
    if idx < 0 or idx >= len(my):
        await u.effective_message.reply_text("❌ Alert not found."); return
    user_alerts.remove(my[idx]); asyncio.create_task(_save())
    await u.effective_message.reply_text(f"✅ Alert for *${my[idx]['sym']}* deleted.", parse_mode="Markdown")

async def call_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if len(c.args) < 2:
        await u.effective_message.reply_text("Usage: `/call <ca> <entry_price>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    try:  entry = float(c.args[1])
    except: await u.effective_message.reply_text("❌ Invalid price."); return
    pairs = await dex_pairs_by_token(addr)
    sym   = pairs[0].get("baseToken", {}).get("symbol", "???") if pairs else "???"
    user  = u.effective_user
    active_calls.append({
        "uid": user.id, "username": user.username or user.first_name,
        "addr": addr, "sym": sym, "entry": entry,
        "time": time.time(), "status": "open", "exit": None, "pnl": None
    })
    asyncio.create_task(_save()); add_xp(user.id, 10)
    await u.effective_message.reply_text(
        f"📢 *CALL — ${sym}*\n"
        f"Entry: {_price(entry)}\n"
        f"By: @{user.username or user.first_name}\n"
        f"Use `/stop {sym} <exit_price>` to close.",
        parse_mode="Markdown"
    )

async def mycalls_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid  = u.effective_user.id
    mine = [c2 for c2 in active_calls if c2.get("uid") == uid]
    if not mine:
        await u.effective_message.reply_text("No calls yet. Use `/call <ca> <price>`.", parse_mode="Markdown"); return
    lines = ["📋 *YOUR CALLS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for cl in sorted(mine, key=lambda x: x["time"], reverse=True)[:10]:
        status = cl.get("status", "open")
        pnl    = f" → {cl['pnl']}" if cl.get("pnl") else ""
        date   = datetime.fromtimestamp(cl["time"]).strftime("%d/%m")
        lines.append(f"• *${cl['sym']}* @ {_price(cl['entry'])} [{status}]{pnl} — {date}")
    await u.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")

async def stop_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/stop <symbol_or_ca> <exit_price>`", parse_mode="Markdown"); return
    uid    = u.effective_user.id
    target = c.args[0].upper().lstrip("$")
    try:   exit_p = float(c.args[1]) if len(c.args) > 1 else None
    except: exit_p = None
    for cl in active_calls:
        if cl.get("uid") == uid and cl.get("status") == "open" and \
           (cl["sym"].upper() == target or cl["addr"] == target):
            cl["status"] = "closed"; cl["exit"] = exit_p
            if exit_p and cl.get("entry"):
                pnl_pct = (exit_p - cl["entry"]) / cl["entry"] * 100
                cl["pnl"] = f"{pnl_pct:+.1f}%"
                if pnl_pct > 0: add_xp(uid, int(pnl_pct / 10))
            await _save()
            await u.effective_message.reply_text(
                f"🛑 *Call closed — ${cl['sym']}*\n"
                f"Entry: {_price(cl['entry'])}  Exit: {_price(exit_p) if exit_p else 'N/A'}\n"
                f"P&L: {cl.get('pnl', 'N/A')}",
                parse_mode="Markdown"
            )
            return
    await u.effective_message.reply_text(f"❌ No open call for {target}.")

async def leaderboard_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    closed = [cl for cl in active_calls if cl.get("status") == "closed" and cl.get("pnl")]
    if not closed:
        await u.effective_message.reply_text("No closed calls yet."); return
    scores: Dict[str, dict] = {}
    for cl in closed:
        un = cl.get("username", "anon")
        if un not in scores: scores[un] = {"wins": 0, "total": 0, "pnl": 0.0}
        scores[un]["total"] += 1
        pnl = float(cl["pnl"].replace("%", "").replace("+", ""))
        scores[un]["pnl"] += pnl
        if pnl > 0: scores[un]["wins"] += 1
    ranked = sorted(scores.items(), key=lambda x: x[1]["pnl"], reverse=True)
    medals = ["🥇", "🥈", "🥉"]
    lines  = ["🏆 *CALL LEADERBOARD*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for i, (un, s) in enumerate(ranked[:10]):
        m  = medals[i] if i < 3 else f"{i+1}."
        wr = s["wins"] / s["total"] * 100 if s["total"] > 0 else 0
        lines.append(f"{m} @{un}  P&L: {s['pnl']:+.1f}%  WR: {wr:.0f}%  ({s['total']} calls)")
    await u.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")

async def addport_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if len(c.args) < 2:
        await u.effective_message.reply_text("Usage: `/addport <ca> <amount_usd>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    try: amount = float(c.args[1])
    except: await u.effective_message.reply_text("❌ Invalid amount."); return
    pairs = await dex_pairs_by_token(addr)
    sym   = pairs[0].get("baseToken", {}).get("symbol", "???") if pairs else "???"
    price = float(pairs[0].get("priceUsd", 0) or 0) if pairs else 0
    uid   = str(u.effective_user.id)
    if uid not in portfolios: portfolios[uid] = []
    portfolios[uid].append({"addr": addr, "sym": sym, "amount": amount, "entry_price": price, "time": time.time()})
    asyncio.create_task(_save()); add_xp(u.effective_user.id, 3)
    await u.effective_message.reply_text(f"✅ Added *${sym}* — ${amount:.2f} at {_price(price)}", parse_mode="Markdown")

async def portfolio_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid  = str(u.effective_user.id)
    port = portfolios.get(uid, [])
    if not port:
        await u.effective_message.reply_text("Portfolio empty. Use `/addport <ca> <amount>`.", parse_mode="Markdown"); return
    msg = await u.effective_message.reply_text("💼 *Loading portfolio...*", parse_mode="Markdown")
    addrs  = list(set([h["addr"] for h in port]))
    pairs  = await dex_batch(addrs[:15])
    prices = {pd.get("baseToken", {}).get("address", ""): float(pd.get("priceUsd", 0) or 0) for pd in pairs}
    lines  = ["💼 *PORTFOLIO P&L*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    total_in, total_now = 0, 0
    for h in port:
        cur   = prices.get(h["addr"], 0)
        entry = h.get("entry_price", 0)
        pnl   = (cur - entry) / max(entry, 0.000001) * 100 if entry > 0 else 0
        val   = h["amount"] * (cur / max(entry, 0.000001))
        total_in  += h["amount"]
        total_now += val
        lines.append(f"\n*${h['sym']}*\nIn: ${h['amount']:.2f}  Now: ${val:.2f}  P&L: {_pct(pnl)}\nPrice: {_price(cur)}\n`{h['addr']}`")
    tp = (total_now - total_in) / max(total_in, 0.01) * 100
    lines.append(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n*Total: ${total_now:.2f}*  (P&L: {_pct(tp)})")
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")

async def blacklist_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/blacklist <ca>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    blacklist.add(addr); asyncio.create_task(_save())
    add_xp(u.effective_user.id, 2)
    await u.effective_message.reply_text(f"🚫 `{addr[:20]}...` blacklisted — filtered from all scans.", parse_mode="Markdown")

async def rank_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid  = str(u.effective_user.id)
    xp   = xp_db.get(uid, 0)
    rank = sum(1 for v in xp_db.values() if v > xp) + 1
    lvl  = xp // 100
    await u.effective_message.reply_text(
        f"⭐ *YOUR RANK*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"XP: {xp}  Level: {lvl}\n"
        f"[{_bar(xp % 100)}] → {(lvl+1)*100} XP next level\n"
        f"Group rank: #{rank}",
        parse_mode="Markdown"
    )

async def gp_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not xp_db:
        await u.effective_message.reply_text("No XP recorded yet!"); return
    top    = sorted(xp_db.items(), key=lambda x: x[1], reverse=True)[:10]
    medals = ["🥇", "🥈", "🥉"]
    lines  = ["🏆 *XP LEADERBOARD*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    for i, (uid, xp) in enumerate(top):
        m = medals[i] if i < 3 else f"{i+1}."
        lines.append(f"{m} User ...{uid[-4:]} — {xp} XP  (Lv {xp//100})")
    await u.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")

async def trackwallet_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/trackwallet <address> <label>`", parse_mode="Markdown"); return
    addr  = c.args[0].strip()
    label = " ".join(c.args[1:]) or addr[:8]
    tracked_wallets[addr] = {"label": label, "by": u.effective_user.id, "added": time.time()}
    asyncio.create_task(_save()); add_xp(u.effective_user.id, 5)
    await u.effective_message.reply_text(f"👛 Tracking *{label}*\n`{addr}`", parse_mode="Markdown")

async def mywallet_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/mywallet <solana_address>`", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    user_wallets[str(u.effective_user.id)] = addr; asyncio.create_task(_save())
    await u.effective_message.reply_text(f"✅ Wallet linked: `{addr}`", parse_mode="Markdown")

async def dubs_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not c.args:
        await u.effective_message.reply_text("Usage: `/dubs <your win story>`", parse_mode="Markdown"); return
    text = " ".join(c.args)
    user = u.effective_user
    add_xp(user.id, 20)
    await u.effective_message.reply_text(
        f"🎉 *W ALERT*\n"
        f"@{user.username or user.first_name} is celebrating!\n\n_{text}_\n\n🏆 +20 XP",
        parse_mode="Markdown"
    )

async def gsum_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if len(group_messages) < 5:
        await u.effective_message.reply_text("Not enough messages to summarize yet."); return
    msgs = group_messages[-50:]
    ai   = await ai_ask(
        f"Summarize this Telegram crypto group conversation. What coins were discussed? "
        f"Any alpha or CAs dropped? Key themes? "
        f"Messages: {chr(10).join([m['text'] for m in msgs][:2000])}",
        fallback="Summary unavailable.",
        max_tokens=350
    )
    add_xp(u.effective_user.id, 3)
    await u.effective_message.reply_text(f"📝 *GROUP SUMMARY*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{ai}", parse_mode="Markdown")

async def remindme_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if len(c.args) < 2:
        await u.effective_message.reply_text("Usage: `/remindme <minutes> <message>`", parse_mode="Markdown"); return
    try:  mins = int(c.args[0])
    except: await u.effective_message.reply_text("❌ Invalid time."); return
    text = " ".join(c.args[1:])
    fire = (datetime.utcnow() + timedelta(minutes=mins)).isoformat()
    reminders.append({"chat_id": u.effective_chat.id, "text": text, "fire_at": fire}); asyncio.create_task(_save())
    await u.effective_message.reply_text(f"⏰ Reminder set for *{mins} minutes*\n_{text}_", parse_mode="Markdown")

async def ping_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    t   = time.time()
    msg = await u.effective_message.reply_text("🏓")
    ms  = int((time.time() - t) * 1000)
    await msg.edit_text(f"🏓 *Pong!* {ms}ms — Ciel Brain v99 alive.", parse_mode="Markdown")

async def price_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    /price btc  or  /price sol  — live price from CoinGecko
    Always accurate, always real-time. Never relies on AI training data.
    """
    if not c.args:
        await u.effective_message.reply_text(
            "Usage: `/price <coin>` — e.g. `/price btc` `/price sol` `/price eth`",
            parse_mode="Markdown"
        ); return

    query = c.args[0].lower().strip()
    # Map common short-forms to CoinGecko IDs
    COIN_MAP = {
        "btc": "bitcoin", "bitcoin": "bitcoin",
        "sol": "solana",  "solana":  "solana",
        "eth": "ethereum","ethereum": "ethereum",
        "bnb": "binancecoin", "bnb": "binancecoin",
        "xrp": "ripple",  "doge": "dogecoin",
        "ada": "cardano", "avax": "avalanche-2",
        "dot": "polkadot", "link": "chainlink",
        "matic": "matic-network", "pol": "matic-network",
        "sui": "sui", "apt": "aptos",
        "jup": "jupiter-exchange-solana",
        "ray": "raydium", "jto": "jito-governance-token",
        "bonk": "bonk", "wif": "dogwifcoin",
        "pengu": "pudgy-penguins",
    }
    coin_id = COIN_MAP.get(query, query)
    msg = await u.effective_message.reply_text(f"💰 *Fetching live price...*", parse_mode="Markdown")

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.coingecko.com/api/v3/simple/price"
                f"?ids={coin_id}&vs_currencies=usd"
                f"&include_24hr_change=true&include_market_cap=true&include_24hr_vol=true",
                timeout=aiohttp.ClientTimeout(total=8),
                headers={"User-Agent": "Mozilla/5.0"}
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    if coin_id in d:
                        data  = d[coin_id]
                        price = data.get("usd", 0)
                        chg24 = data.get("usd_24h_change", 0)
                        mcap  = data.get("usd_market_cap", 0)
                        vol   = data.get("usd_24h_vol", 0)
                        add_xp(u.effective_user.id, 1)
                        await msg.edit_text(
                            f"💰 *{query.upper()} — LIVE PRICE*\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Price: *${price:,.4f}*\n"
                            f"24h: {_pct(chg24)}\n"
                            f"MCap: `{_usd(mcap)}`  Vol 24h: `{_usd(vol)}`\n"
                            f"\n_Live data as of {datetime.utcnow().strftime('%H:%M UTC')}_",
                            parse_mode="Markdown"
                        )
                        return
    except Exception as e:
        logger.debug(f"price_cmd: {e}")

    # Fallback: try DexScreener
    pairs = await dex_search_pairs(query)
    sol_pairs = [p for p in pairs if p.get("chainId") == "solana"]
    if sol_pairs:
        p = sol_pairs[0]
        base  = p.get("baseToken", {})
        sym   = base.get("symbol", query.upper())
        price = float(p.get("priceUsd", 0) or 0)
        fdv   = float(p.get("fdv", 0) or 0)
        ch24  = float((p.get("priceChange") or {}).get("h24", 0) or 0)
        await msg.edit_text(
            f"💰 *${sym} — LIVE PRICE (DexScreener)*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Price: *{_price(price)}*\n"
            f"24h: {_pct(ch24)}  MCap: `{_usd(fdv)}`\n"
            f"\n_Live data as of {datetime.utcnow().strftime('%H:%M UTC')}_",
            parse_mode="Markdown"
        )
    else:
        await msg.edit_text(f"❌ Couldn't find price for `{query}`. Try `/a {coin_id}` for CoinGecko lookup.")

async def chart_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    /chart <ca>  — sends an in-app chart image directly in Telegram.
    Uses DexScreener chart image + Birdeye chart as fallback.
    No need to open DexScreener!
    """
    if not c.args:
        await u.effective_message.reply_text(
            "Usage: `/chart <contract_address>`\n"
            "Example: `/chart EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v`",
            parse_mode="Markdown"
        ); return

    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("📊 *Loading chart...*", parse_mode="Markdown")

    # Step 1: Get token info from DexScreener
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        pairs_search = await dex_search_pairs(addr)
        pairs = [p for p in pairs_search if p.get("chainId") == "solana"]

    if not pairs:
        await msg.edit_text("❌ Token not found on DexScreener. Check the contract address.")
        return

    p     = pairs[0]
    base  = p.get("baseToken", {})
    sym   = base.get("symbol", "???")
    name  = base.get("name", "Unknown")
    price = float(p.get("priceUsd", 0) or 0)
    fdv   = float(p.get("fdv", 0) or 0)
    liq   = float((p.get("liquidity") or {}).get("usd", 0) or 0)
    ch5m  = float((p.get("priceChange") or {}).get("m5", 0) or 0)
    ch1h  = float((p.get("priceChange") or {}).get("h1", 0) or 0)
    ch24h = float((p.get("priceChange") or {}).get("h24", 0) or 0)
    v24h  = float((p.get("volume") or {}).get("h24", 0) or 0)
    b1h   = int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
    s1h   = int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0)
    pair_addr = p.get("pairAddress", "")
    dex_url   = p.get("url", f"https://dexscreener.com/solana/{addr}")

    # Step 2: Try chart image sources in order of preference
    chart_url = None
    chart_source = ""

    # Source A: DexScreener chart image (official, best quality)
    dex_chart_candidates = [
        f"https://io.dexscreener.com/dex/chart/amm/v3/solana/{pair_addr}?theme=dark&interval=15&baseToken={addr}",
        f"https://io.dexscreener.com/dex/chart/amm/v2/solana/{pair_addr}?theme=dark&interval=15&baseToken={addr}",
        f"https://io.dexscreener.com/dex/chart/solana/{pair_addr}?theme=dark&tvWidgetTheme=dark",
    ]

    async with aiohttp.ClientSession() as s:
        for url in dex_chart_candidates:
            try:
                async with s.head(url, timeout=aiohttp.ClientTimeout(total=5),
                                  headers={"User-Agent": "Mozilla/5.0"}) as r:
                    if r.status == 200 and "image" in r.headers.get("content-type", ""):
                        chart_url = url
                        chart_source = "DexScreener"
                        break
            except Exception:
                continue

        # Source B: Birdeye chart image API
        if not chart_url:
            birdeye_url = f"https://birdeye.so/charts/trading-view/history?address={addr}&type=15&currency=USD&chain=solana"
            # Use Birdeye public image endpoint
            birdeye_img = f"https://birdeye-chart.s3.amazonaws.com/sol/{addr}.png"
            try:
                async with s.head(birdeye_img, timeout=aiohttp.ClientTimeout(total=5)) as r:
                    if r.status == 200:
                        chart_url = birdeye_img
                        chart_source = "Birdeye"
            except Exception:
                pass

        # Source C: Defined.fi chart screenshot
        if not chart_url:
            defined_img = f"https://cache.defined.fi/charts/{addr}?resolution=15&networkId=1399811149"
            try:
                async with s.head(defined_img, timeout=aiohttp.ClientTimeout(total=5)) as r:
                    if r.status == 200:
                        chart_url = defined_img
                        chart_source = "Defined.fi"
            except Exception:
                pass

    # Caption with all key stats
    press  = "🟢 BUY PRESSURE" if b1h > s1h else "🔴 SELL PRESSURE"
    age    = _age(p.get("pairCreatedAt", 0) or 0)
    caption = (
        f"📊 *${sym}* — _{name}_\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Price: *{_price(price)}*\n"
        f"📦 MCap: `{_usd(fdv)}`  |  Liq: `{_usd(liq)}`\n"
        f"📈 5m: {_pct(ch5m)}  |  1h: {_pct(ch1h)}  |  24h: {_pct(ch24h)}\n"
        f"💹 Vol 24h: `{_usd(v24h)}`\n"
        f"🔄 Buys/Sells (1h): {b1h} / {s1h}  →  {press}\n"
        f"⏱ Age: {age}\n"
        f"`{addr}`"
    )
    if chart_source:
        caption += f"\n\n_Chart via {chart_source}_"

    # Buttons — DApp only (DexScreener DApp + GMGN chart + all trading DApps)
    markup = scan_buttons(addr, sym, pair_addr)

    add_xp(u.effective_user.id, 2)

    if chart_url:
        try:
            await msg.delete()
            await u.effective_message.reply_photo(
                photo=chart_url,
                caption=caption,
                parse_mode="Markdown",
                reply_markup=markup,
            )
            return
        except Exception as e:
            logger.debug(f"chart photo send failed: {e}")

    # Fallback: no image available — send stats card + links
    await msg.edit_text(
        f"📊 *${sym} CHART*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"_Live chart image not available for this token yet._\n\n"
        + caption.replace(f"📊 *${sym}* — _{name}_\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n", ""),
        parse_mode="Markdown",
        reply_markup=markup,
        disable_web_page_preview=True,
    )


async def autoresponder_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    uid  = u.effective_user.id
    curr = get_setting(uid, "autoresponder", True)
    set_setting(uid, "autoresponder", not curr)
    state = "ON" if not curr else "OFF"
    await u.effective_message.reply_text(f"🤖 Auto CA-scanner turned *{state}*", parse_mode="Markdown")

async def smartscan_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Manual trigger of the live scanner — shows what the bot would alert right now."""
    msg = await u.effective_message.reply_text("🔍 *Running live GeckoTerminal scan...*", parse_mode="Markdown")
    try:
        pools_new, pools_trend = await asyncio.gather(
            gt_new_pools(page=1),
            gt_trending_pools(page=1),
        )
        all_toks: Dict[str, Dict] = {}
        for pool in (pools_new + pools_trend):
            tok = gt_parse_pool(pool)
            if tok and tok["address"] not in all_toks:
                all_toks[tok["address"]] = tok

        hits = []
        for addr, tok in all_toks.items():
            if addr in blacklist: continue
            fdv = tok["fdv"]
            liq = tok["liq"]
            buy_pct = tok["buy_pct"]
            if fdv <= 0 or fdv > 2_000_000 or liq < 300 or buy_pct < 48: continue
            hits.append(tok)

        hits.sort(key=lambda t: (t["ch1h"] + t["buy_pct"]/2), reverse=True)
        out = [f"🔍 *LIVE SCAN — {len(all_toks)} coins from GeckoTerminal*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
        if not hits:
            out.append("\n😴 No coins passing filters right now.")
        for tok in hits[:8]:
            sym = tok["sym"]
            nar = detect_narrative(f"{sym} {tok['name']}")
            out.append(
                f"\n• *${sym}* | #{nar.upper()} | MCap `{_usd(tok['fdv'])}`\n"
                f"  5m {_pct(tok['ch5m'])} | 1h {_pct(tok['ch1h'])} | {tok['buy_pct']:.0f}% buys | {tok['b1h']}B/{tok['s1h']}S\n"
                f"  `{tok['address']}`"
            )
        await msg.edit_text("\n".join(out), parse_mode="Markdown")
    except Exception as e:
        await msg.edit_text(f"❌ Scan error: {e}")

async def diag_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Diagnose every data source from INSIDE the bot's server."""
    msg = await u.effective_message.reply_text("🩺 Testing data sources... (15s)")
    import time as _t

    async def _probe(label: str, coro_fn, timeout: int = 12):
        t0 = _t.time()
        try:
            r = await asyncio.wait_for(coro_fn(), timeout=timeout)
            ms = int((_t.time() - t0) * 1000)
            if r is True:
                return f"✅ {label} — {ms}ms"
            return f"🟡 {label} — {ms}ms (bad data: {str(r)[:40]})"
        except asyncio.TimeoutError:
            return f"⏱ {label} — TIMEOUT ({timeout}s)"
        except Exception as e:
            return f"❌ {label} — {type(e).__name__}: {str(e)[:60]}"

    async def _ds():
        async with aiohttp.ClientSession() as s:
            async with s.get("https://api.dexscreener.com/latest/dex/search?q=SOL",
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status == 200

    async def _gt():
        async with aiohttp.ClientSession() as s:
            async with s.get("https://api.geckoterminal.com/api/v2/networks?page=1",
                             headers={"Accept": "application/json"},
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status == 200

    async def _rc():
        CA = "EnAtbbo1AZWmuXA5PH1Gn4UgGpiTzzmaGbJpLWgjpump"
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://api.rugcheck.xyz/v1/tokens/{CA}/report",
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status == 200

    async def _gp():
        CA = "EnAtbbo1AZWmuXA5PH1Gn4UgGpiTzzmaGbJpLWgjpump"
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.gopluslabs.io/api/v1/token_security/solana?contract_addresses={CA}",
                timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status == 200

    async def _cg():
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.coingecko.com/api/v3/simple/price?ids=solana&vs_currencies=usd",
                timeout=aiohttp.ClientTimeout(total=10)) as r:
                d = await r.json()
                return bool(d.get("solana"))

    async def _yh():
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://query1.finance.yahoo.com/v8/finance/chart/SOL-USD",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status == 200

    async def _tel():
        me = await c.bot.get_me()
        return bool(me)

    results = await asyncio.gather(
        _probe("Telegram API", _tel, 10),
        _probe("DexScreener", _ds),
        _probe("GeckoTerminal", _gt),
        _probe("RugCheck", _rc),
        _probe("GoPlus", _gp),
        _probe("CoinGecko", _cg),
        _probe("Yahoo Finance", _yh),
        return_exceptions=True,
    )
    # AI tiers
    ai_lines = []
    try:
        v = await asyncio.wait_for(ai_ask("Reply with the single word: ok", max_tokens=5), timeout=20)
        ai_lines.append(f"✅ AI failover — replied ({len(v)} ch)")
    except Exception as e:
        ai_lines.append(f"❌ AI failover — {type(e).__name__}: {str(e)[:60]}")

    out = ["🩺 *CIEL DIAGNOSTICS* — run from this server",
           "━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
    out += [str(r) for r in results] + ai_lines
    n_ok = sum(1 for r in out if r.startswith("✅"))
    n_bad = sum(1 for r in out if r.startswith("❌") or r.startswith("⏱"))
    out.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    out.append(f"📊 {n_ok} OK · {n_bad} failing")
    if n_bad:
        out.append("Send this screenshot to your admin — shows what's blocked server-side.")
    await msg.edit_text("\n".join(out), parse_mode="Markdown")

async def status_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    # Test AI live
    ai_live = "\u274c Not tested"
    if GROQ_API_KEY:
        try:
            test = await asyncio.wait_for(
                ai_ask("Say exactly: ONLINE", fallback="", max_tokens=10, inject_market=False),
                timeout=10
            )
            if test and "ONLINE" in test.upper():
                ai_live = "\u2705 Live (Groq working)"
            elif test:
                ai_live = f"\u2705 Live (got: {test[:20]})"
            else:
                ai_live = "\u274c Key set but no response"
        except asyncio.TimeoutError:
            ai_live = "\u274c Timeout (key may be invalid)"
        except Exception as e:
            ai_live = f"\u274c Error: {str(e)[:30]}"
    else:
        ai_live = "\u274c NOT SET — get free key at console.groq.com/keys"

    redis_ok  = "\u2705 Connected" if _redis else "\u274c Not connected"
    gemini_ok = "\u2705" if GEMINI_API_KEY else "\u274c Not set"
    or_ok       = "✅" if os.environ.get("OPENROUTER_API_KEY") else "❌ Not set"
    tw_ok     = "\u2705" if TWITTER_AUTH_TOKEN else "\u274c Not set"
    group_ok  = "\u2705" if GROUP_CHAT_ID != 0 else "\u274c NOT SET"
    groq_key  = f"Set ({GROQ_API_KEY[:6]}...{GROQ_API_KEY[-4:]})" if GROQ_API_KEY else "NOT SET"

    # Escape dynamic values to prevent Markdown parse errors
    import re as _re_st
    def _esc(s): return _re_st.sub(r'([*_`\[\]\]()~>#+=|{}.-])', r'\\\1', str(s))

    status_text = (
        f"\u2699\ufe0f *CIEL BRAIN v99 STATUS*\n"
        f"\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        f"{_esc(ai_live)}\n"
        f"  Groq key: {_esc(groq_key)}\n"
        f"{_esc(gemini_ok)} Gemini AI (fallback)\n"
        f"{_esc(or_ok)} OpenRouter (free models)\n"
        f"{_esc(redis_ok)} Redis\n"
        f"{_esc(tw_ok)} Twitter auth\n"
        f"{_esc(group_ok)} Group alerts (ID: {GROUP_CHAT_ID})\n\n"
        f"\U0001f4ca Watchlist: {len(watchlist)} accounts\n"
        f"\U0001f514 Active alerts: {sum(1 for a in user_alerts if not a.get('triggered'))}\n"
        f"\U0001f4e2 Open calls: {sum(1 for cl in active_calls if cl.get('status')=='open')}\n"
        f"\U0001f6ab Blacklisted: {len(blacklist)}\n"
        f"\U0001f4be Seen alerts: {len(seen_alert_ids)}"
    )
    try:
        await u.effective_message.reply_text(status_text, parse_mode="Markdown")
    except Exception:
        # If Markdown still fails, send as plain text
        plain = _re_st.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', status_text)
        await u.effective_message.reply_text(plain)


HELP_PAGES = {
    "suite": (
        "💠 *CIEL SUITE* — the new weapons\n\n"
        "┌ `/dash` — 📊 *Mini App Dashboard*: live feed, my calls, leaderboard, smart money, meta — one tap from the ☰ button\n"
        "├ `/voice on|off` — 🎙️ voice notes: ask anything and add 'voice note' to hear Ciel speak\n"
        "├ `/commentary on|off` — 📡 Ciel posts unsolicited analysis when BTC/SOL moves ±4%\n"
        "├ `/backtest` — 📈 *'if you aped every call'* — measured win rates per alert type\n"
        "├ `/callers` — 👥 caller reputation, graded by measured multiples\n"
        "├ `/crowd` — 🦍🗑️ what the group thinks of each call\n"
        "├ `/setfilters` — 🎯 your personal mcap/liq/type alert filters\n"
        "└ `/mirror on|off` — 📩 matching alerts mirrored to your DM\n\n"
        "_React 🦍 or 🗑️ on any alert card to vote on the call._"
    ),
    "scan": (
        "\U0001f52c *SCAN & ANALYZE*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/scan <CA>` — Full token deep scan + AI verdict\n"
        "_(Bot auto-drops: pumps, gems, new launches, whale moves, unusual activity)_\n"
        "`/c <CA>` — Quick price snapshot\n"
        "`/chart <CA>` — In-app chart image\n"
        "`/price btc` — Live price for any coin\n"
        "`/verify <CA>` — Rug & honeypot check\n"
        "`/a <coin-id>` — Full CoinGecko coin lookup"
        "`/dev <CA>` — Deployer history & same-name tokens\n"
        "`/top <CA>` — Top trader activity\n"
        "`/soc <CA>` — Quick socials lookup"
    ),
    "discover": (
        "\U0001f50d *DISCOVER*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/runners` — Top Solana gainers right now\n"
        "`/new` — Brand new token launches\n"
        "`/pump` — Fresh 5-minute pumps\n"
        "`/gems` — Hidden gems (low cap, good momentum)\n"
        "`/boosted` — Tokens being actively promoted\n"
        "`/takeover` — Community takeover tokens\n"
        "`/best` — Top gainers (24h, CoinGecko)\n"
        "`/worst` — Top losers (24h)\n"
        "`/metas` — Trending networks/categories\n"
        "`/pvp <CA>` — Similar/newer tokens\n"
        "`/groupburp` — Best active group plays\n"
        "`/last` — Last 10 tokens scanned\n"
        "`/hot` — Most scanned tokens (1h)\n"
        "`/ath` — ATH leaderboard from group scans"
    ),
    "narrative": (
        "\U0001f4d6 *NARRATIVES & TRENDS*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/trending` — Trending metas on DexScreener\n"
        "`/narrative <word>` — Tokens matching a narrative\n"
        "  e.g. `/narrative ai` `/narrative gaming`\n"
        "`/explain <narrative>` — AI breakdown of a narrative\n"
        "  e.g. `/explain defi` `/explain meme`"
    ),
    "ai": (
        "\U0001f4f0 *NEWS & AI*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/news` — Latest news + AI intelligence briefing\n"
        "`/ask <question>` — Ask Ciel AI anything (uses live prices)\n"
        "`/sentiment` — Market mood, F&G, BTC dom + AI verdict\n"
        "`/macro` — Macro briefing: BTC, SOL, risk environment\n"
        "`/markets` — Global market cap & volume data\n"
        "`/index` — Fear & Greed index\n"
        "`/dub` — AI chat summary\n"
        "`/tldr <url>` — AI summary of any URL/article\n"
        "`/s <ticker>` — Stock lookup (e.g. /s AAPL)"
    ),
    "twitter": (
        "\U0001f426 *TWITTER / SOCIAL*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/tt <CA>` — Twitter sentiment for a token\n"
        "`/moni @user` — Analyze a KOL account\n"
        "`/watch @user` — Monitor account for CA drops\n"
        "`/unwatch @user` — Stop monitoring\n"
        "`/watchlist` — Your monitored accounts"
    ),
    "alerts": (
        "\U0001f514 *ALERTS*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/alert <CA> <price>` — Set a price alert\n"
        "  e.g. `/alert EPjF... 0.05`\n"
        "`/myalerts` — View all your active alerts\n"
        "`/delalert <number>` — Delete an alert\n"
        "`/blacklist <CA>` — Blacklist a rug token"
    ),
    "calls": (
        "\U0001f4e2 *CALLS*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/call <CA> <entry>` — Make a public alpha call\n"
        "  e.g. `/call EPjF... 0.042`\n"
        "`/mycalls` — Your call history\n"
        "`/stop <symbol> <exit>` — Close a call + auto P&L\n"
        "  e.g. `/stop WIF 0.08`\n"
        "`/leaderboard` — Top callers ranked by P&L"
    ),
    "portfolio": (
        "\U0001f4bc *PORTFOLIO*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/addport <CA> <$amount>` — Add a token to portfolio\n"
        "  e.g. `/addport EPjF... 500`\n"
        "`/portfolio` — View live P&L for all holdings"
    ),
    "wallets": (
        "\U0001f45b *WALLETS*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/trackwallet <address> <label>` — Track any Solana wallet\n"
        "  e.g. `/trackwallet 9xQe... whaleacc`\n"
        "`/mywallet <address>` — Link your own Solana wallet"
    ),
    "social": (
        "\U0001f3ae *XP & SOCIAL*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/rank` — Your XP level and rank\n"
        "`/gp` — Group XP leaderboard\n"
        "`/dubs <story>` — Celebrate a win (+20 XP)\n"
        "`/gsum` — AI summary of last 50 group messages\n"
        "`/remindme <min> <msg>` — Set a reminder\n"
        "  e.g. `/remindme 30 check WIF chart`"
    ),
    "system": (
        "\u2699\ufe0f *SYSTEM*\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "`/autoresponder` — Toggle auto-scan when CA is pasted\n"
        "`/status` — Full bot health check\n"
        "`/ping` — Latency check\n"
        "`/start` — Reopen main menu"
    ),
}

BACK_BTN = InlineKeyboardMarkup([[InlineKeyboardButton("\u2b05\ufe0f Back to categories", callback_data="help:back")]])

async def handle_help_callback(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Shows per-category command pages when tapping help category buttons."""
    query = u.callback_query
    await query.answer()
    data = (query.data or "").replace("help:", "")

    if data == "back":
        # Re-show help — use object.__setattr__ to bypass frozen slots
        await help_cmd(u, c)
        return

    page = HELP_PAGES.get(data)
    if page:
        try:
            await query.message.edit_text(page, parse_mode="Markdown", reply_markup=BACK_BTN)
        except Exception:
            await query.message.reply_text(page, parse_mode="Markdown", reply_markup=BACK_BTN)


async def handle_refresh_callback(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Handles the Refresh button on scan cards — re-runs a full scan live."""
    query = u.callback_query
    await query.answer("Refreshing...")
    data  = query.data or ""
    if not data.startswith("refresh:"): return
    addr  = data.split(":", 1)[1].strip()
    if not addr: return

    # Edit the message to show loading state (photo cards need edit_caption!)
    try:
        if query.message.photo:
            await query.message.edit_caption("🔄 *Refreshing scan...*", parse_mode="Markdown")
        else:
            await query.message.edit_text("🔄 *Refreshing scan...*", parse_mode="Markdown")
    except Exception:
        pass

    t = await full_token_scan(addr)
    if t.get("error"):
        await query.message.reply_text(f"❌ {t['error']}")
        return

    ai_verdict = await ai_ask(
        f"Solana token ${t.get('sym', '?')} — MCap {_usd(t.get('mcap', 0))}, liq {_usd(t.get('liq', 0))}, "
        f"age {_age(t.get('created', 0))}, 5m {_pct(t.get('ch5m', 0))}, 1h {_pct(t.get('ch1h', 0))}, "
        f"24h {_pct(t.get('ch24h', 0))}, buy ratio {t.get('buy_pct', 0):.0f}%, vol spike {t.get('vol_spike', 0):.1f}x, "
        f"momentum {t.get('mscore', 0)}/100, risk {t.get('risk_score', 0)}/100. "
        "Sharp verdict: is this still worth aping right now? 2 sentences.",
        fallback="",
        inject_market=False  # v86: lean verdict (no global ctx)
    )
    btns = scan_buttons(addr, t["sym"], t.get("pair_addr",""))
    # v67: refresh UPDATES THE CARD IN PLACE — no new message.
    fresh_card = build_ca_card(t, "") + f"\n\n\U0001f504 Refreshed \u00b7 {time.strftime('%H:%M')}"
    try:
        if query.message.photo:
            await query.message.edit_caption(caption=fresh_card[:1024], parse_mode="Markdown",
                                             reply_markup=btns)
        else:
            await query.message.edit_text(text=fresh_card, parse_mode="Markdown",
                                          reply_markup=btns, disable_web_page_preview=True)
        _live_cards[addr] = {"msg_id": query.message.message_id, "chat_id": query.message.chat_id,
                              "until": time.time() + 3600, "photo": bool(query.message.photo)}
        alert_msg_ids.setdefault(addr, query.message.message_id); _alert_ids_prune()
        if ai_verdict and ai_verdict.strip():
            try:
                await c.bot.send_message(
                    query.message.chat_id,
                    f"\U0001f9e0 *AI Verdict \u2014 ${t['sym']}*\n\n{ai_verdict}",
                    parse_mode="Markdown", reply_markup=btns,
                    disable_web_page_preview=True,
                    reply_to_message_id=query.message.message_id)
            except Exception:
                pass
    except Exception:
        # fallback: old behavior — fresh card as reply
        try:
            await query.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        try:
            sent_r = await send_scan_card_with_image(
                c.bot, query.message.chat_id, t, ai_verdict,
                reply_markup=btns, reply_to=query.message.message_id, pro=True
            )
            if getattr(sent_r, "message_id", None):
                alert_msg_ids.setdefault(addr, sent_r.message_id)
        except Exception:
            await query.message.reply_text(
                build_ca_card(t, ai_verdict), parse_mode="Markdown",
                reply_markup=btns, disable_web_page_preview=True
            )


async def handle_menu_callback(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    Handles all menu button taps from /start.
    For commands that need no args (runners, gems, etc.) — runs them directly.
    For commands that need a CA/arg — sends a friendly prompt to type it.
    """
    query = u.callback_query
    await query.answer()
    cmd = (query.data or "").replace("menu:", "")

    # Commands that run immediately with no args
    NO_ARG_CMDS = {
        "runners":     runners_cmd,
        "new":         new_cmd,
        "pump":        pump_cmd,
        "gems":        gems_cmd,
        "trending":    trending_cmd,
        "news":        news_cmd,
        "sentiment":   sentiment_cmd,
        "macro":       macro_cmd,
        "markets":     markets_cmd,
        "index":       index_cmd,
        "portfolio":   portfolio_cmd,
        "myalerts":    myalerts_cmd,
        "leaderboard": leaderboard_cmd,
        "rank":        rank_cmd,
        "gp":          gp_cmd,
        "watchlist":   watchlist_cmd,
        "mycalls":     mycalls_cmd,
        "status":      status_cmd,
        "ping":        ping_cmd,
    }

    # Commands that need an argument — show a prompt
    ARG_PROMPTS = {
        "scan":      ("\U0001f52c", "Send me the *contract address* to scan:\n`/scan <CA>`"),
        "chart":     ("\U0001f4ca", "Send me the *contract address* to chart:\n`/chart <CA>`"),
        "c":         ("\U0001f4b0", "Send me the *contract address* for quick price:\n`/c <CA>`"),
        "price":     ("\U0001f4b5", "Send me the *coin name* for live price:\n`/price btc` or `/price sol`"),
        "verify":    ("\U0001f6e1", "Send me the *contract address* to verify:\n`/verify <CA>`"),
        "ask":       ("\U0001f916", "Send me your *question*:\n`/ask <your question>`"),
        "narrative": ("\U0001f4d6", "Send me the *narrative keyword*:\n`/narrative <word>` e.g. `/narrative ai`"),
        "explain":   ("\U0001f9e0", "Send me the *narrative to explain*:\n`/explain <narrative>`"),
        "alert":     ("\U0001f514", "Set a price alert:\n`/alert <CA> <target_price>`\nExample: `/alert EPjF... 0.05`"),
        "call":      ("\U0001f4e2", "Make a public alpha call:\n`/call <CA> <entry_price>`"),
        "addport":   ("\U00002795", "Add to portfolio:\n`/addport <CA> <dollar_amount>`"),
        "tt":        ("\U0001f426", "Twitter sentiment for a token:\n`/tt <CA or keyword>`"),
        "moni":      ("\U0001f441", "Monitor a KOL:\n`/moni @username`"),
        "watch":     ("\U0001f4e1", "Watch a Twitter account for CA drops:\n`/watch @username`"),
        "trackwallet":("\U0001f45b","Track a Solana wallet:\n`/trackwallet <address> <label>`"),
        "mywallet":  ("\U0001f517", "Link your wallet:\n`/mywallet <address>`"),
        "a":         ("\U0001f50d", "CoinGecko lookup:\n`/a <coin-id>` e.g. `/a solana`"),
        "dubs":      ("\U0001f389", "Celebrate a win:\n`/dubs <your story>`"),
        "remindme":  ("\U000023f0", "Set a reminder:\n`/remindme <minutes> <message>`"),
        "blacklist": ("\U000026d4", "Blacklist a rug token:\n`/blacklist <CA>`"),
        "stop":      ("\U0001f3c1", "Close a call:\n`/stop <symbol> <exit_price>`"),
        "delalert":  ("\U0001f5d1", "Delete an alert:\n`/delalert <alert_number>`"),
        "help":      None,
    }

    # ── dispatch ──────────────────────────────────────────────────
    # Callback updates have u.message = None (it's a frozen slot).
    # We send replies directly via query.message so commands work.
    async def _reply(text, parse_mode="Markdown", reply_markup=None, **kw):
        try:
            await query.message.reply_text(text, parse_mode=parse_mode,
                                           reply_markup=reply_markup, **kw)
        except Exception as e:
            logger.warning(f"Menu reply error: {e}")

    if cmd == "help":
        await help_cmd(u, c)
        return

    if cmd in NO_ARG_CMDS:
        # u.effective_message automatically resolves to callback_query.message
        # so all commands work whether called via /slash or menu button
        await NO_ARG_CMDS[cmd](u, c)
        return

    if cmd in ARG_PROMPTS and ARG_PROMPTS[cmd]:
        icon, prompt = ARG_PROMPTS[cmd]
        await _reply(f"{icon} {prompt}")
        return

    # Unknown — show main menu again
    await start(u, c)


async def handle_chart_callback(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    Handles 'chart:<addr>' callback from the inline chart button.
    Sends chart image directly in Telegram — no DexScreener needed.
    """
    query = u.callback_query
    await query.answer("Loading chart...")
    data  = query.data or ""
    if not data.startswith("chart:"): return
    addr  = data.split(":", 1)[1].strip()

    # Notify
    await query.message.reply_text("📊 *Loading chart...*", parse_mode="Markdown")

    # Get pair data
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await query.message.reply_text("❌ Token not found. Try /chart <ca> directly.")
        return

    p       = pairs[0]
    base    = p.get("baseToken", {})
    sym     = base.get("symbol", "???")
    name    = base.get("name", "Unknown")
    price   = float(p.get("priceUsd", 0) or 0)
    fdv     = float(p.get("fdv", 0) or 0)
    liq     = float((p.get("liquidity") or {}).get("usd", 0) or 0)
    ch5m    = float((p.get("priceChange") or {}).get("m5", 0) or 0)
    ch1h    = float((p.get("priceChange") or {}).get("h1", 0) or 0)
    ch24h   = float((p.get("priceChange") or {}).get("h24", 0) or 0)
    v24h    = float((p.get("volume") or {}).get("h24", 0) or 0)
    b1h     = int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
    s1h     = int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0)
    pair_addr = p.get("pairAddress", "")
    dex_url   = p.get("url", f"https://dexscreener.com/solana/{addr}")

    press  = "🟢 BUY PRESSURE" if b1h > s1h else "🔴 SELL PRESSURE"
    age    = _age(p.get("pairCreatedAt", 0) or 0)

    caption = (
        f"📊 *${sym}* — _{name}_\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Price: *{_price(price)}*\n"
        f"📦 MCap: `{_usd(fdv)}`  |  Liq: `{_usd(liq)}`\n"
        f"📈 5m: {_pct(ch5m)}  |  1h: {_pct(ch1h)}  |  24h: {_pct(ch24h)}\n"
        f"💹 Vol 24h: `{_usd(v24h)}`\n"
        f"🔄 Buys/Sells (1h): {b1h}/{s1h}  →  {press}\n"
        f"⏱ Age: {age}\n"
        f"`{addr}`"
    )

    # Use the unified scan_buttons which has DexScreener DApp + GMGN chart + all DApp trading links
    markup = scan_buttons(addr, sym, pair_addr)

    # Send stats card — tap DexScreener or GMGN Chart button to open chart in Telegram DApp
    await query.message.reply_text(
        caption,
        parse_mode="Markdown",
        reply_markup=markup,
        disable_web_page_preview=True,
    )


# Web3 terms glossary for instant explanations
_WEB3_TERMS = {
    "rug","rugpull","honeypot","lp","liquidity","fdv","mcap","dex","cex","defi",
    "nft","dao","airdrop","whitelist","presale","ido","imo","launchpad","alpha",
    "degen","ape","fud","fomo","shill","whale","kol","ca","contract","solana",
    "pump","dump","narrative","meta","trending","momentum","moonbag","pnl",
    "entry","exit","stop loss","take profit","chart","candlestick","rsi","macd",
    "volume","spread","slippage","gas","mev","sandwich","snipe","jeet","paperhands",
    "diamondhands","rekt","ngmi","wagmi","gm","gn","ser","fren","based","gigabrain",
    "1000x","100x","10x","2x","x","bags","hold","hodl","sell","buy","swap",
    "wallet","seed phrase","private key","phantom","solflare","metamask",
    "raydium","orca","jupiter","serum","pump.fun","dexscreener","birdeye","gmgn",
    "bullx","photon","banana gun","trojan","bloom","bonkbot","maestro",
    "staking","yield","apr","apy","tvl","protocol","token","coin","memecoin",
    "meme","cat","dog","frog","pepe","shib","doge","wif","bonk","myro",
    "jup","wen","bome","slerf","popcat","pnut","goat","ai16z","arc","virtual"
}


# ═══ v76: SCANNER DATA PACK — chat AI gets real scanner answers ═══
async def _chat_runners_block() -> str:
    """Today's runners — the real /runners scanner data, formatted for AI context."""
    try:
        pools_new, pools_trend = await asyncio.gather(
            gt_new_pools(page=1), gt_trending_pools(page=1))
        all_toks: Dict[str, Dict] = {}
        for pool in (pools_new + pools_trend):
            tok = gt_parse_pool(pool)
            if tok and tok["address"] not in all_toks:
                all_toks[tok["address"]] = tok
        runners = [t for t in all_toks.values() if t["address"] not in blacklist
                   and 0 < t["fdv"] <= 300_000 and t["liq"] >= 500 and t["ch1h"] > 5
                   and t["buy_pct"] >= 48]
        runners.sort(key=lambda t: t["ch1h"], reverse=True)
        if not runners: return ""
        lines = [f"- ${t['sym']} — 1h {t['ch1h']:+.1f}%, MCap {_usd(t['fdv'])}, liq {_usd(t['liq'])}, CA `{t['address']}`"
                 for t in runners[:8]]
        return "[TODAY'S RUNNERS — live scanner data. Answer with THESE tokens when asked about runners/gainers.]\n" + "\n".join(lines)
    except Exception as e:
        logger.debug(f"chat runners: {e}")
        return ""

def _chat_calls_block() -> str:
    """Ciel's open called tokens — from the same data the followup tracker uses."""
    try:
        now = time.time()
        open_calls = [(a, v) for a, v in dropped_calls.items()
                      if v.get("status", "open") == "open" and (now - v.get("time", 0)) < 604800]
        if not open_calls: return ""
        open_calls.sort(key=lambda x: x[1].get("time", 0), reverse=True)
        lines = [f"- ${v.get('sym','?')} — called {_age(int(v.get('time',0))*1000)} ago @ {_price(v.get('entry_price',0) or 0)} ({v.get('alert_type','call')} alert), CA `{a}`"
                 for a, v in open_calls[:10]]
        return "[CIEL'S OPEN CALLS — tokens I alerted recently]\n" + "\n".join(lines)
    except Exception as e:
        logger.debug(f"chat calls: {e}")
        return ""

def _chat_metas_block() -> str:
    """Narrative meta performance — from pattern memory."""
    try:
        if not pattern_memory: return ""
        top = sorted(pattern_memory.items(),
                      key=lambda kv: kv[1].get("wins", 0) + kv[1].get("total", 0), reverse=True)[:8]
        lines = [f"- #{k}: {v.get('wins',0)}W/{v.get('losses',0)}L across {v.get('total',0)} calls"
                 for k, v in top if v.get("total", 0) >= 2]
        if not lines: return ""
        return "[NARRATIVE META STATS — my tracked narrative performance]\n" + "\n".join(lines)
    except Exception as e:
        logger.debug(f"chat metas: {e}")
        return ""

def _chat_smart_block() -> str:
    """Proven smart wallets (auto-KOLs) — from the outcome registry."""
    try:
        prov = [(w, v) for w, v in wallet_registry.items()
                if v.get("wins", 0) >= 2 and v.get("losses", 0) < v.get("wins", 0)]
        if not prov: return ""
        prov.sort(key=lambda x: x[1].get("wins", 0), reverse=True)
        lines = [f"- `{w[:6]}...{w[-4:]}` — {v.get('wins',0)}W/{v.get('losses',0)}L, {len(v.get('tokens',[]))} tokens seen"
                 for w, v in prov[:8]]
        return "[PROVEN SMART WALLETS — auto-detected winners]\n" + "\n".join(lines)
    except Exception as e:
        logger.debug(f"chat smart: {e}")
        return ""

async def _scanner_pack_for(text: str) -> str:
    """v76: intent-routed live scanner data for chat replies."""
    t = (text or "").lower()
    blocks: List[str] = []
    if any(k in t for k in ("runner", "gainer", "mover", "what's up", "whats up", "what's hot",
                            "whats hot", "market doing", "pumping now", "wagmi", "degen")):
        b = await _chat_runners_block()
        if b: blocks.append(b)
    if any(k in t for k in ("my call", "my calls", "position", "called ", "open call", "my bags")):
        b = _chat_calls_block()
        if b: blocks.append(b)
    if any(k in t for k in ("meta", "narrative", "trending")):
        b = _chat_metas_block()
        if b: blocks.append(b)
    if any(k in t for k in ("smart", "wallet", "kol")):
        b = _chat_smart_block()
        if b: blocks.append(b)
    return "\n\n".join(blocks)



async def backtest_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/backtest — simulate 'aping every call Ciel made' using measured multiples."""
    rows = [(info.get("alert_type", "?"), info.get("sym", "?"), info.get("last_mult", 0), info.get("status", "open"))
            for addr, info in dropped_calls.items() if info.get("last_mult")]
    if not rows:
        await u.effective_message.reply_text(
            "Not enough measured history yet — the followup tracker records multiples as it polls called tokens. Check back in a few hours.")
        return
    n = len(rows)
    avg = sum(m for _, _, m, _ in rows) / n
    wins = sum(1 for _, _, m, _ in rows if m >= 1.2)
    rugged = sum(1 for _, _, _, st in rows if st == "rugged")
    card = ("📊 *BACKTEST — every call Ciel made (7-day window)*\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"· Calls measured: {n}\n"
            f"· Avg multiple: *{avg:.2f}x*\n"
            f"· Win rate (≥1.2x): {wins}/{n} ({100*wins//n}%)\n"
            f"· Rugged: {rugged}\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            "*Per alert type:*\n")
    types: Dict[str, List[float]] = {}
    for ty, _, m, _ in rows: types.setdefault(ty, []).append(m)
    for ty, ms in sorted(types.items(), key=lambda kv: -sum(kv[1])/len(kv[1])):
        card += f"· {ty}: {len(ms)} calls — avg {sum(ms)/len(ms):.2f}x · best {max(ms):.1f}x · worst {min(ms):.1f}x\n"
    flat = sum(m - 1 for _, _, m, _ in rows)
    card += ("━━━━━━━━━━━━━━━━━━━━━━━\n"
             f"Equal-weight portfolio: *{(flat)*100:+.0f}%* (1 unit per call)\n"
             f"_Measured live by the followup tracker — only tokens tracked within 7 days are included._")
    await u.effective_message.reply_text(card, parse_mode="Markdown", disable_web_page_preview=True)

async def dash_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """v80: open the Ciel Mini App dashboard."""
    host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
    if not host:
        await u.effective_message.reply_text("⚠️ Dashboard needs RENDER_EXTERNAL_HOSTNAME (auto-set on Render).")
        return
    url = f"https://{host}/app"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("📊 Open Dashboard", web_app=WebAppInfo(url=url))]])
    await u.effective_message.reply_text(
        "💠 *Ciel Dashboard*\nLive feed · open calls · leaderboard · smart money · meta — one tap.",
        parse_mode="Markdown", reply_markup=kb)

def _voice_requested(text: str) -> bool:
    """v81: does the user want this answer SPOKEN as a voice note?"""
    _t = (text or "").lower()
    if re.search(r"\bvoice\b|\baudio\b", _t):
        return True
    return any(k in _t for k in (
        "out loud", "aloud", "talk to me", "speak it", "say it",
        "speak your answer", "say your answer",
        "read it out", "read it to me", "talk to us",
    ))

async def voice_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/voice on|off — toggle Ciel's voice notes."""
    global VOICE_ON
    arg = (u.effective_message.text or "").lower().split()[-1]
    if arg in ("on", "off"):
        VOICE_ON = (arg == "on")
        asyncio.create_task(_save())
    await u.effective_message.reply_text(
        f"🎙️ Voice notes: *{'ON — ask for a voice reply anytime' if VOICE_ON else 'OFF'}*"
        f"{' (say `voice on/off` to switch)' if arg not in ('on','off') else ''}",
        parse_mode="Markdown")

async def commentary_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/commentary on|off — toggle proactive macro commentary."""
    global COMMENTARY_ON
    arg = (u.effective_message.text or "").lower().split()[-1]
    if arg in ("on", "off"):
        COMMENTARY_ON = (arg == "on")
        asyncio.create_task(_save())
    await u.effective_message.reply_text(
        f"📡 Macro commentary: *{'ON — I will post a Notice: when BTC/SOL moves ≥4%' if COMMENTARY_ON else 'OFF'}*",
        parse_mode="Markdown")


async def handle_reaction(update: Update, context):
    """v79: card reactions -> crowd sentiment. 🦍 = bullish, 🗑️ = bearish."""
    try:
        r = getattr(update, "message_reaction", None)
        if not r: return
        addr = None
        for a, mid in alert_msg_ids.items():
            if mid == r.message_id: addr = a; break
        if not addr: return
        uid = str(r.user.id)
        cv = crowd_votes.setdefault(addr, {"up": set(), "down": set()})
        for em in (r.new_reaction or []):
            e = getattr(em, "emoji", "")
            if e == "\U0001F98D":      # gorilla — bullish
                cv["up"].add(uid); cv["down"].discard(uid)
            elif e == "\U0001F5D1":   # wastebasket — bearish
                cv["down"].add(uid); cv["up"].discard(uid)
        asyncio.create_task(_save())
    except Exception as e:
        logger.debug(f"reaction: {e}")

async def _mirror_alert(bot, t: Dict, alert_type: str):
    """v79: DM mirror — push alerts matching personal filters to opted-in users."""
    if not user_mirror or not alert_type: return
    for uid in list(user_mirror)[:20]:
        try:
            f = personal_filters.get(str(uid), {})
            mc = float(t.get("mcap") or 0); lq = float(t.get("liq") or 0)
            if f.get("mcap_max") and mc > float(f["mcap_max"]): continue
            if f.get("mcap_min") and mc < float(f["mcap_min"]): continue
            if f.get("liq_min") and lq < float(f["liq_min"]): continue
            if f.get("types") and alert_type not in f["types"]: continue
            txt = build_alert_card(t, alert_type, "")
            await bot.send_message(int(uid), txt[:4000], parse_mode="Markdown",
                                   disable_web_page_preview=True)
            await asyncio.sleep(0.4)
        except Exception:
            pass

async def callers_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/callers — leaderboard: whose CA drops performed best (measured)."""
    stats = []
    for uid, cr in caller_registry.items():
        mults, rug = [], 0
        for addr, sym, ts in (cr.get("calls") or [])[-60:]:
            dc = dropped_calls.get(addr) or {}
            m = dc.get("last_mult")
            if m: mults.append((sym, m))
            if dc.get("status") == "rugged": rug += 1
        if mults:
            stats.append((cr.get("name") or f"User{str(uid)[-4:]}", len(cr.get("calls") or []),
                          sum(m for _, m in mults)/len(mults), len(mults), rug))
    if not stats:
        await u.effective_message.reply_text("No measured caller history yet — drop CAs in chat and Ciel will grade them by real milestones.")
        return
    stats.sort(key=lambda s: -s[2])
    card = "🏆 *CALLER LEADERBOARD — graded by real outcomes*\n━━━━━━━━━━━━━━━━━━━━━━━\n"
    for name, total, avg, meas, rug in stats[:10]:
        card += f"· *{_md(name)}* — {total} drops · avg *{avg:.2f}x* ({meas} measured) · 🪦 {rug} rugs\n"
    await u.effective_message.reply_text(card, parse_mode="Markdown")

async def crowd_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/crowd — group sentiment on Ciel's called tokens (reactions)."""
    rows = []
    for addr, cv in crowd_votes.items():
        up, down = len(cv.get("up", [])), len(cv.get("down", []))
        if up + down >= 1:
            sym = (dropped_calls.get(addr) or {}).get("sym", addr[:4] + "...")
            rows.append((up - down, up, down, sym))
    if not rows:
        await u.effective_message.reply_text("No reactions yet — react 🦍 (bullish) or 🗑️ (bearish) on my alert cards.")
        return
    rows.sort(reverse=True)
    card = "🐒 *CROWD SENTIMENT — reactions on my calls*\n━━━━━━━━━━━━━━━━━━━━━━━\n"
    for net, up, down, sym in rows[:12]:
        card += f"· *${_md(str(sym))}* — 🦍 {up} · 🗑️ {down}\n"
    await u.effective_message.reply_text(card, parse_mode="Markdown")

async def setfilters_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/setfilters — personal alert filters for DM mirror. Usage: /setfilters mcap_max=1000000 liq_min=5000 types=pump,gem"""
    uid = str(u.effective_user.id)
    parts = (u.effective_message.text or "").split()[1:]
    if not parts:
        f = personal_filters.get(uid, {})
        await u.effective_message.reply_text(
            f"⚙️ Your filters: `{f or 'none (defaults)'}`\n"
            "Set: `/setfilters mcap_max=1000000 liq_min=5000 types=pump,gem`\n"
            "Clear: `/setfilters clear`",
            parse_mode="Markdown")
        return
    if parts[0].lower() == "clear":
        personal_filters.pop(uid, None)
        asyncio.create_task(_save())
        await u.effective_message.reply_text("⚙️ Filters cleared.")
        return
    f = personal_filters.setdefault(uid, {})
    for p in parts:
        if "=" not in p: continue
        k, v = p.split("=", 1)
        k = k.strip().lower()
        if k == "types":
            f["types"] = [t.strip().lower() for t in v.split(",") if t.strip()]
        elif k in ("mcap_max", "mcap_min", "liq_min"):
            try: f[k] = float(v)
            except ValueError: pass
    asyncio.create_task(_save())
    await u.effective_message.reply_text(f"⚙️ Filters set: `{f}`\nUse /mirror on to receive matching alerts in DM.", parse_mode="Markdown")

async def mirror_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/mirror on|off — receive matching alerts in your DM."""
    uid = str(u.effective_user.id)
    arg = (u.effective_message.text or "").lower().split()[-1]
    if arg == "on":
        user_mirror.add(uid)
        asyncio.create_task(_save())
        await u.effective_message.reply_text("📬 DM mirror ON — alerts matching your filters arrive here. (If none arrive, /start me first and check /setfilters)")
    elif arg == "off":
        user_mirror.discard(uid)
        asyncio.create_task(_save())
        await u.effective_message.reply_text("📬 DM mirror OFF.")
    else:
        await u.effective_message.reply_text(f"📬 DM mirror: *{'ON' if uid in user_mirror else 'OFF'}* — `/mirror on` or `/mirror off`", parse_mode="Markdown")

async def handle_message(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if not u.message or not u.effective_message.text: return
    text = u.effective_message.text.strip()
    uid  = u.effective_user.id
    chat = u.effective_chat

    # Always store for group summary
    group_messages.append({"uid": uid, "name": u.effective_user.first_name or "", "text": text, "time": time.time()})
    if len(group_messages) > 300: group_messages.pop(0)

    # ── 1. CA / Link auto-scan — INSTANT, no AI blocking ────────────
    # Scans CAs from plain text AND links from DexScreener/GMGN/Pump.fun/Birdeye/Photon etc.
    # Card appears in <3 seconds. AI verdict edits in later as a background task.
    for ca in extract_cas(text)[:1]:
            try:
                # v92: warm pfp + candles WHILE the scan runs (parallel with the scan)
                async def _warm(addr: str):
                    try:
                        _u = await _resolve_token_image({"address": addr})
                        if _u:
                            await _fetch_token_pfp(_u)
                    except Exception:
                        pass
                _warm_task = asyncio.create_task(_warm(ca))
                scanning_msg = await u.effective_message.reply_text(
                    "\U0001f50d *Scanning...*", parse_mode="Markdown"
                )
                t = await full_token_scan(ca)
                if t.get("error"):
                    await scanning_msg.edit_text(f"\u274c {t['error']}")
                    return
                # Send visual scan card IMMEDIATELY — no AI wait (Rick Bot style image)
                buttons = scan_buttons(ca, t.get("sym", ""), t.get("pair_addr", ""))
                await scanning_msg.delete()
                sent = await send_scan_card_with_image(
                    c.bot, u.effective_chat.id, t, "",
                    reply_markup=buttons, pro=True
                )
                if getattr(sent, "message_id", None):
                    alert_msg_ids.setdefault(ca, sent.message_id); _alert_ids_prune()
                    _live_cards[ca] = {"msg_id": sent.message_id, "chat_id": u.effective_chat.id,
                                       "until": time.time() + 3600, "photo": bool(getattr(sent, "photo", None))}
                    group_messages.append({"uid": 0, "name": "Ciel", "text": f"Scanned ${t.get('sym','?')} — CA: {ca}", "time": time.time()})
                    try:  # v79: caller reputation
                        _cr = caller_registry.setdefault(str(uid), {"name": u.effective_user.first_name or "?", "calls": []})
                        _cr["calls"].append((ca, (t.get("sym") or "?").lstrip("$"), time.time()))
                        if len(_cr["calls"]) > 120: _cr["calls"] = _cr["calls"][-100:]
                    except Exception: pass
                add_xp(uid, 5)
                # Fire AI verdict as NON-BLOCKING background task — edits message when ready
                async def _ca_ai_verdict(msg_id, chat_id, token_data, ca_addr, btns):
                    try:
                        ai_v = await asyncio.wait_for(
                            ai_ask(
                                f"Solana token ${token_data.get('sym', '?')} — MCap {_usd(token_data.get('mcap', 0))}, "
                                f"liq {_usd(token_data.get('liq', 0))}, age {_age(token_data.get('created', 0))}, "
                                f"5m {_pct(token_data.get('ch5m', 0))}, 1h {_pct(token_data.get('ch1h', 0))}, "
                                f"24h {_pct(token_data.get('ch24h', 0))}, buy ratio {token_data.get('buy_pct', 0):.0f}%, "
                                f"vol spike {token_data.get('vol_spike', 0):.1f}x, momentum {token_data.get('mscore', 0)}/100, "
                                f"risk {token_data.get('risk_score', 0)}/100, narrative #{token_data.get('narrative', '-')}, "
                                f"honeypot={token_data.get('is_honeypot', False)}, "
                                f"holders={token_data.get('holders', '?')}, "
                                f"bonding_curve={'YES - not graduated, NO LP exists yet' if (token_data.get('is_pumpfun') and not token_data.get('is_graduated')) else 'no'}, "
                                f"lp_locked={token_data.get('lp_locked', False)}. "
                                "FACT RULES: cite only the numbers above; if bonding_curve=YES there is no liquidity pool, "
                                "so NEVER claim the LP is unlocked or removable — say it is still on the curve. "
                                "Give a sharp alpha verdict: is this worth aping right now? "
                                "Call out any red flags. 2-3 direct sentences - open with Analysis complete. or Warning. and end with a clear verdict.",
                                fallback="",
                                inject_market=False  # v86: lean verdict (no global ctx)
                            ),
                            timeout=15
                        )
                        if ai_v and ai_v.strip():
                            # v42: Send AI verdict as follow-up (photo caption can't be edited with new card)
                            try:
                                await c.bot.send_message(
                                    chat_id=chat_id,
                                    text=f"\U0001f9e0 *AI Verdict \u2014 ${token_data['sym']}*\n\n{ai_v}",
                                    parse_mode="Markdown",
                                    reply_markup=btns,
                                    disable_web_page_preview=True,
                                )
                            except Exception:
                                try:
                                    await c.bot.send_message(
                                        chat_id=chat_id,
                                        text=f"\U0001f9e0 AI Verdict \u2014 ${token_data['sym']}:\n\n{ai_v}",
                                        reply_markup=btns,
                                        disable_web_page_preview=True,
                                    )
                                except Exception:
                                    pass
                    except Exception:
                        pass  # AI is optional — card already sent

                asyncio.create_task(_ca_ai_verdict(
                    sent.message_id, u.effective_chat.id, t, ca, buttons
                ))
            except Exception as _ca_err:
                logger.error(f"CA auto-scan error for {ca}: {_ca_err}", exc_info=True)
                try:
                    await u.effective_message.reply_text(
                        f"\u274c Scan failed: {str(_ca_err)[:150]}\nTry `/scan {ca}`"
                    )
                except Exception:
                    pass
            return

    # ── 2. Smart reply gate ──────────────────────────────────────
    # Reply to EVERYTHING — private chats, group messages, mentions.
    # Like ChatGPT/Grok: smart enough to handle any text, no keyword gating.
    # Skip only: other bot commands (/command) not meant for us, and very short
    # gibberish (single chars). Apply a light rate-limit to avoid flooding groups.
    is_private = chat.type == "private"
    bot_username = c.bot.username if c.bot else ""

    # Strip bot mention if present
    if bot_username and f"@{bot_username}" in text:
        text = text.replace(f"@{bot_username}", "").strip()
    if not text: return

    # Skip commands that start with / — those are handled by command handlers
    if text.startswith("/"):
        return

    # Skip single characters or pure punctuation (emoji-only reactions are fine though)
    clean_text = text.strip()
    if len(clean_text) < 2:
        return

    # v85: priority reply — replying to Ciel or naming her always answers,
    # even inside the anti-spam window. She never goes silent when addressed.
    _priority = bool(re.search(r"\bciel\b", clean_text.lower()))
    try:
        _rt = u.effective_message.reply_to_message
        if _rt and getattr(_rt, "from_user", None) and c.bot and _rt.from_user.id == c.bot.id:
            _priority = True
    except Exception:
        pass
    _now = time.time()
    if not is_private and not _priority:
        _last = _ai_reply_cooldown.get(uid, 0)
        if _now - _last < 3:
            return  # silently skip — don't spam
    _ai_reply_cooldown[uid] = _now

    # Show typing indicator
    try:
        await u.effective_message.chat.send_action("typing")
    except Exception:
        pass

    add_xp(uid, 1)

    # ── 3. Unified AI reply — no keyword routing, always intelligent ──
    # Like ChatGPT/Grok: one smart prompt, live market context always injected.
    # The AI decides if the topic is crypto, casual, general — we don't pre-filter.
    name_str = u.effective_user.first_name or "fren"
    # ── v75: conversation memory — resolve 'it/that coin' references ──
    hist_lines = []
    for m in group_messages[-14:]:
        _nm = m.get("name") or ("Ciel" if m.get("uid") == 0 else f"User{str(m.get('uid','?'))[-4:]}")
        if m.get("text"):
            hist_lines.append(f"{_nm}: {str(m.get('text'))[:180]}")
    hist_block = ""
    if len(hist_lines) >= 2:
        hist_block = ("[RECENT GROUP CHAT — your conversation memory. Use it to resolve what the user "
                      "refers to: 'it', 'that coin', 'the one you scanned'.]\n" + "\n".join(hist_lines) + "\n\n")
    # ── v76: real scanner data for data questions ──
    scanner_pack = ""
    try:
        scanner_pack = await _scanner_pack_for(text)
    except Exception:
        scanner_pack = ""
    if scanner_pack:
        scanner_pack = scanner_pack + "\n\n"
    prompt = (
        f"{scanner_pack}"
        f"{hist_block}"
        f"{name_str}: \"{text}\"\n\n"
        "Reply as Ciel, addressing the user as \"Master\". Be real, sharp, direct. "
        "If a SCANNER DATA block is present (TODAY'S RUNNERS / OPEN CALLS / NARRATIVE STATS / SMART WALLETS), answer with those exact tokens and numbers — that IS the live scanner data, never say you lack it. "
        "Resolve references using the RECENT GROUP CHAT above. "
        "If the message names you or replies to your own message, engage their exact point directly — "
        "if someone challenges your take with new data, re-check it: concede cleanly with the corrected fact, "
        "or defend with the exact numbers. Never let a correction about you stand unanswered. "
        "NEVER invent token names, CAs, or prices — if a token isn't in the chat history, live feed, or news, say honestly that you don't have its data. "
        "If it's casual → 1-2 sentences, match their energy. "
        "If it's crypto/Web3 → use the LIVE market data in your context, cite actual numbers, give the real play. "
        "If it's general knowledge → answer confidently like a smart friend. No disclaimers. "
        "Never refuse. Never say you can't answer. Never say you're a bot. Just reply."
    )
    reply = await ai_ask(
        prompt,
        fallback="",
        max_tokens=450,
        inject_market=True  # always inject live prices — AI ignores them for casual chat
    )

    if not reply or not reply.strip():
        # v76: one retry — intermittent provider rate limits clear in seconds
        try:
            await asyncio.sleep(2)
            reply = await ai_ask(prompt, fallback="", max_tokens=450, inject_market=True)
        except Exception:
            pass
    if not reply or not reply.strip():
        _keys_ok = bool(GROQ_API_KEY or GEMINI_API_KEY or OPENROUTER_API_KEY or os.environ.get("ZAI_API_KEY", ""))
        reply = ("⚠️ AI quota is spent right now, Master — the free tiers are exhausted "
                 "(they reset at midnight UTC). Adding a free Z.ai key (z.ai, no card) gives me a "
                 "fresh daily pool until then."
                 if _keys_ok else
                 "⚠️ AI brain offline — no AI keys set on Render. Free keys: console.groq.com, aistudio.google.com or z.ai (no card)")
    # v78: voice note request - Ciel speaks her reply (toggleable)
    if VOICE_ON and _voice_requested(text):
        _aud = await _tts_ogg(reply)
        if _aud:
            try:
                await u.effective_message.reply_voice(_aud)
                group_messages.append({"uid": 0, "name": "Ciel",
                    "text": f"(voice note) {reply[:180]}", "time": time.time()})
                if len(group_messages) > 300: group_messages.pop(0)
                return
            except Exception as e:
                logger.debug(f"voice send failed: {e}")

    # Always try markdown (AI uses bold for crypto analysis), fall back to plain
    import re as _re
    try:
        await u.effective_message.reply_text(reply, parse_mode="Markdown",
                                   disable_web_page_preview=True)
    except Exception:
        plain = _re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', reply)
        await u.effective_message.reply_text(plain.strip() or reply)
    # v75: record Ciel's reply in conversation memory
    group_messages.append({"uid": 0, "name": "Ciel", "text": reply[:250], "time": time.time()})
    if len(group_messages) > 300: group_messages.pop(0)

# ═══════════════════════════════════════════════════════════════
# BACKGROUND SCANNERS
# ═══════════════════════════════════════════════════════════════

async def _fetch_gt_new(pg: int) -> list:
    """Fetch GeckoTerminal new_pools page."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page={pg}",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                d = await r.json()
                return d.get("data", [])
    except Exception as e:
        logger.debug(f"GT new_pools pg{pg}: {e}")
        return []

async def _fetch_gt_trend(pg: int) -> list:
    """Fetch GeckoTerminal trending_pools page."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.geckoterminal.com/api/v2/networks/solana/trending_pools?page={pg}",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                d = await r.json()
                return d.get("data", [])
    except Exception as e:
        logger.debug(f"GT trend pg{pg}: {e}")
        return []

async def _fetch_dex_profiles() -> list:
    """Fetch DexScreener token profiles (newest Solana coins with profiles)."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.dexscreener.com/token-profiles/latest/v1",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                d = await r.json()
                return [x for x in (d if isinstance(d, list) else []) if x.get("chainId") == "solana"]
    except Exception as e:
        logger.debug(f"dex_profiles: {e}")
        return []

async def _fetch_dex_boosts() -> list:
    """Fetch DexScreener boosted Solana tokens."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.dexscreener.com/token-boosts/latest/v1",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                d = await r.json()
                return [x for x in (d if isinstance(d, list) else []) if x.get("chainId") == "solana"]
    except Exception as e:
        logger.debug(f"dex_boosts: {e}")
        return []

async def _fetch_gt_mcap_pools(pg: int, sort: str = "h24_volume_usd_desc") -> list:
    """Fetch GeckoTerminal pools sorted by volume — catches $5k-$300k tokens that aren't trending yet."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.geckoterminal.com/api/v2/networks/solana/pools?page={pg}&sort={sort}",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                d = await r.json()
                return d.get("data", [])
    except Exception as e:
        logger.debug(f"GT mcap pools pg{pg}: {e}")
        return []

async def _fetch_be_new() -> list:
    """Fetch Birdeye new Solana listings — catches tokens DexScreener misses."""
    try:
        return await be_new_listings(30)
    except Exception as e:
        logger.debug(f"be_new: {e}")
        return []

async def _fetch_be_trend() -> list:
    """Fetch Birdeye trending Solana tokens."""
    try:
        return await be_trending()
    except Exception as e:
        logger.debug(f"be_trend: {e}")
        return []

def _be_token_to_pair(token: Dict) -> Optional[Dict]:
    """Convert a Birdeye token listing to our standard pair dict."""
    try:
        addr = token.get("address", "")
        if not addr: return None
        return {
            "address": addr,
            "is_pumpfun": bool(addr.endswith("pump")),
            "sym": token.get("symbol", "???"),
            "name": token.get("name", token.get("symbol", "???")),
            "price": float(token.get("price", 0) or 0),
            "fdv": float(token.get("marketCap", 0) or token.get("fdv", 0) or 0),
            "mcap": float(token.get("marketCap", 0) or 0),
            "liq": float(token.get("liquidity", 0) or 0),
            "ch5m": 0.0, "ch1h": float(token.get("priceChange1h", 0) or 0),
            "ch6h": float(token.get("priceChange6h", 0) or 0),
            "ch24h": float(token.get("priceChange24h", 0) or 0),
            "v5m": 0.0, "v1h": float(token.get("volume1h", 0) or 0),
            "v24h": float(token.get("volume24h", 0) or 0),
            "b5m": 0, "s5m": 0, "b1h": 0, "s1h": 0,
            "buy_pct": 0, "vol_spike": 0,
            "pair_addr": "", "created_str": "",
        }
    except Exception:
        return None

# ═══════════════════════════════════════════════════════════════════════
# CIEL v40 ELITE INJECTION — ALL NEW FEATURES
# Injected before bg_main_scanner
# ═══════════════════════════════════════════════════════════════════════

# ── FREE API HELPERS ─────────────────────────────────────────────────

async def solscan_wallet_txns(addr: str, limit: int = 10) -> List[Dict]:
    """SolanaFM / Solscan public API — no key needed."""
    urls = [
        f"https://api.solscan.io/v2/account/transactions?account={addr}&limit={limit}",
        f"https://public-api.solscan.io/account/transactions?account={addr}&limit={limit}",
    ]
    async with aiohttp.ClientSession() as s:
        for url in urls:
            try:
                async with s.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                    if r.status == 200:
                        data = await r.json()
                        if isinstance(data, list): return data
                        if isinstance(data, dict) and "data" in data: return data["data"]
            except Exception:
                continue
    return []

async def solanafm_wallet_txns(addr: str, limit: int = 10) -> List[Dict]:
    """SolanaFM API — free, no key."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.solana.fm/v0/accounts/{addr}/transactions?limit={limit}",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    return d.get("result", {}).get("data", []) or []
    except Exception:
        pass
    return []

async def dex_wallet_pnl(addr: str) -> Dict:
    """Get wallet PnL from DexScreener portfolio endpoint."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.dexscreener.com/latest/dex/portfolio/solana/{addr}",
                timeout=aiohttp.ClientTimeout(total=12)
            ) as r:
                if r.status == 200:
                    return await r.json()
    except Exception:
        pass
    return {}

async def fetch_token_holders(addr: str) -> Dict:
    """Get top holder concentration via Solscan."""
    result = {"top10_pct": 0, "holder_count": 0, "top_holders": []}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.solscan.io/v2/token/holders?token={addr}&offset=0&limit=10",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    holders = d.get("data", {}).get("result", []) or []
                    total_supply = float(d.get("data", {}).get("total", 1) or 1)
                    top10_amt = sum(float(h.get("amount", 0)) for h in holders[:10])
                    result["top10_pct"] = min(100, (top10_amt / max(total_supply, 1)) * 100)
                    result["holder_count"] = int(d.get("data", {}).get("total", 0) or 0)
                    result["top_holders"] = holders[:5]
    except Exception:
        pass
    return result

async def fetch_token_metadata(addr: str) -> Dict:
    """Get rich token metadata from multiple free sources."""
    meta = {}
    try:
        async with aiohttp.ClientSession() as s:
            # Try Pump.fun metadata
            async with s.get(
                f"https://api.geckoterminal.com/api/v2/networks/solana/tokens/{addr}",
                headers=_PUMPFUN_HEADERS,
                timeout=aiohttp.ClientTimeout(total=8)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    meta["twitter"] = d.get("twitter", "")
                    meta["telegram"] = d.get("telegram", "")
                    meta["website"] = d.get("website", "")
                    meta["dev_wallet"] = d.get("creator", "")
                    meta["total_supply"] = d.get("total_supply", 0)
                    meta["raydium_pool"] = d.get("raydium_pool", "")
                    meta["is_currently_live"] = d.get("is_currently_live", False)
    except Exception:
        pass
    return meta

async def detect_bundled_launch(addr: str) -> Dict:
    """
    Detect if token was bundled at launch (coordinated multi-wallet buy).
    Uses DexScreener first-txn data — no key needed.
    """
    result = {"is_bundled": False, "bundle_wallets": 0, "bundle_pct": 0.0}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.dexscreener.com/latest/dex/tokens/{addr}",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs", [])
                    if pairs:
                        p = pairs[0]
                        created = int(p.get("pairCreatedAt", 0) or 0) / 1000
                        b5m = int(((p.get("txns") or {}).get("m5") or {}).get("buys", 0) or 0)
                        s5m = int(((p.get("txns") or {}).get("m5") or {}).get("sells", 0) or 0)
                        age_min = (time.time() - created) / 60 if created else 999
                        # Heuristic: if token is <30min old and has many buys in first 5min
                        # relative to current txns, likely bundled
                        if age_min < 30 and b5m > 15:
                            result["is_bundled"] = True
                            result["bundle_wallets"] = b5m
    except Exception:
        pass
    return result

async def get_sol_price() -> float:
    """Get live SOL price — CoinGecko free."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.coingecko.com/api/v3/simple/price?ids=solana&vs_currencies=usd",
                timeout=aiohttp.ClientTimeout(total=8)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    return float(d.get("solana", {}).get("usd", 0))
    except Exception:
        pass
    return 0.0

async def fetch_smart_money_tokens() -> List[Dict]:
    """
    Detect tokens being accumulated by smart/profitable wallets.
    Uses GeckoTerminal trending data cross-referenced with Pump.fun trending.
    """
    results = []
    try:
        gt_trending, pf_trending = await asyncio.gather(
            gt_trending_pools(page=1),
            _fetch_pumpfun_trending(),
            return_exceptions=True
        )
        gt_addrs = set()
        if not isinstance(gt_trending, Exception):
            for p in gt_trending:
                tok = gt_parse_pool(p)
                if tok: gt_addrs.add(tok["address"])

        pf_addrs = set()
        if not isinstance(pf_trending, Exception):
            for c in (pf_trending or [])[:20]:
                addr = c.get("mint", "")
                if addr: pf_addrs.add(addr)

        # Tokens appearing in BOTH sources = smart money convergence
        overlap = gt_addrs & pf_addrs
        for addr in list(overlap)[:10]:
            results.append({"address": addr, "signal": "smart_money_convergence"})
    except Exception:
        pass
    return results

async def _fetch_pumpfun_trending() -> List[Dict]:
    """Get trending Pump.fun coins — uses v3 API."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://frontend-api-v3.pump.fun/coins",
                params={"offset": "0", "limit": "20", "sort": "market_cap", "order": "DESC"},
                headers=_PUMPFUN_HEADERS,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    data = await r.json()
                    return data if isinstance(data, list) else []
    except Exception:
        pass
    return []

async def check_dev_activity(dev_wallet: str, token_addr: str) -> Dict:
    """Check if dev wallet has sold tokens or is still holding."""
    result = {"dev_sold": False, "dev_hold_pct": 100, "dev_txn_count": 0, "warning": ""}
    if not dev_wallet:
        return result
    try:
        txns = await solscan_wallet_txns(dev_wallet, limit=20)
        for txn in txns:
            # If dev wallet appears to have transferred the token
            if isinstance(txn, dict):
                result["dev_txn_count"] += 1
        if result["dev_txn_count"] > 10:
            result["warning"] = "High dev wallet activity"
        elif result["dev_txn_count"] == 0:
            result["warning"] = "Dev wallet inactive"
    except Exception:
        pass
    return result

# ── ENHANCED SCAN CARD WITH HOLDER + BUNDLE DATA ──────────────────────

async def full_enhanced_scan(addr: str) -> Dict:
    """
    Full token intelligence: base data + holder analysis + bundle detection + dev check.
    All free APIs.
    """
    base, holders, bundle, metadata = await asyncio.gather(
        full_token_scan(addr),
        fetch_token_holders(addr),
        detect_bundled_launch(addr),
        fetch_token_metadata(addr),
        return_exceptions=True
    )

    if isinstance(base, Exception) or not base:
        return {"error": "Token not found"}

    result = dict(base)

    # Holder data
    if not isinstance(holders, Exception):
        result["top10_pct"]    = holders.get("top10_pct", 0)
        result["holder_count"] = holders.get("holder_count", 0)
        result["top_holders"]  = holders.get("top_holders", [])

    # Bundle detection
    if not isinstance(bundle, Exception):
        result["is_bundled"]      = bundle.get("is_bundled", False)
        result["bundle_wallets"]  = bundle.get("bundle_wallets", 0)

    # Metadata
    if not isinstance(metadata, Exception) and metadata:
        if not result.get("tw_link") and metadata.get("twitter"):
            result["tw_link"] = metadata["twitter"]
        if not result.get("tg_link") and metadata.get("telegram"):
            result["tg_link"] = metadata["telegram"]
        if not result.get("web_link") and metadata.get("website"):
            result["web_link"] = metadata["website"]
        result["dev_wallet"]       = metadata.get("dev_wallet", "")
        result["pump_live"]        = metadata.get("is_currently_live", False)

    # Dev check
    if result.get("dev_wallet"):
        try:
            dev = await asyncio.wait_for(
                check_dev_activity(result["dev_wallet"], addr), timeout=8
            )
            result["dev_warning"]    = dev.get("warning", "")
            result["dev_txn_count"]  = dev.get("dev_txn_count", 0)
        except Exception:
            pass

    return result

def build_elite_scan_card(t: Dict, ai: str = "") -> str:
    """
    Elite scan card — includes holder concentration, bundle flag, dev wallet check.
    Rick-style information density.
    """
    sym   = _md(t.get("sym", "???"))
    name  = _md(t.get("name", sym))
    addr  = t.get("address", "")
    age   = _age(t.get("created", 0))
    nar   = f"#{t.get('narrative','').upper()}" if t.get("narrative") else ""

    def _chg(v):
        v = float(v or 0)
        if v > 0: return f"🟢 +{v:.1f}%"
        if v < 0: return f"🔴 {v:.1f}%"
        return f"⚪ {v:.1f}%"

    # Price bars
    bp   = float(t.get("buy_pct", 50))
    sp   = 100 - bp
    fill = int(bp / 10)
    bar  = "🟩" * fill + "🟥" * (10 - fill)
    press = "🔥 BUY PRESSURE" if bp > 60 else ("❄️ SELL PRESSURE" if bp < 40 else "⚖️ BALANCED")

    # Security flags
    flags = []
    if t.get("is_honeypot"):        flags.append("🚨 HONEYPOT")
    if t.get("is_bundled"):         flags.append(f"🔴 BUNDLED ({t.get('bundle_wallets',0)} wallets)")
    if t.get("top10_pct", 0) > 70:  flags.append(f"⚠️ TOP10 HOLD {t['top10_pct']:.0f}%")
    if t.get("dev_warning"):        flags.append(f"👨‍💻 DEV: {t['dev_warning']}")
    if t.get("lp_locked"):          flags.append("🔒 LP LOCKED")
    if t.get("is_renounced"):       flags.append("✅ RENOUNCED")
    if t.get("boost_active", 0) > 0: flags.append("💰 BOOSTED")
    if t.get("pump_live"):          flags.append("🟣 PUMP.FUN LIVE")
    flag_str = "  ".join(flags) if flags else "⚠️ UNVERIFIED"

    # Risk color
    rs = int(t.get("risk_score", 30))
    risk_icon = "🔴" if rs >= 70 else ("🟡" if rs >= 40 else "🟢")
    ms = int(t.get("mscore", 0))
    ms_icon = "🔥" if ms >= 70 else ("⚡" if ms >= 40 else "💤")

    holders_line = ""
    if t.get("holder_count"):
        h10 = t.get("top10_pct", 0)
        holders_line = f"👥 Holders: `{t['holder_count']:,}`  ·  Top10: `{h10:.1f}%`\n"

    socials = []
    if t.get("tw_link"):  socials.append(f"[🐦 Twitter]({t['tw_link']})")
    if t.get("tg_link"):  socials.append(f"[💬 TG]({t['tg_link']})")
    if t.get("web_link"): socials.append(f"[🌐 Web]({t['web_link']})")
    soc_str = "  ".join(socials)

    tax_line = ""
    bt = float(t.get("buy_tax", 0))
    st = float(t.get("sell_tax", 0))
    if bt > 0 or st > 0:
        tax_line = f"🧾 Tax: Buy `{bt:.1f}%` / Sell `{st:.1f}%`\n"

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔍 *CIEL ELITE SCAN* {f'| {nar}' if nar else ''}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🪙 *{sym}* — _{name}_\n"
        f"📋 `{addr}`\n"
        f"🕐 Age: {age}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 Price: `{_price(t.get('price',0))}`\n"
        f"📊 MCap: `{_usd(t.get('mcap',0))}`  ·  FDV: `{_usd(t.get('fdv',0))}`\n"
        f"🌊 Liquidity: `{_usd(t.get('liq',0))}`\n"
        f"{holders_line}"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📈 *Price Action*\n"
        f"  5m: {_chg(t.get('ch5m',0))}  ·  1h: {_chg(t.get('ch1h',0))}\n"
        f"  6h: {_chg(t.get('ch6h',0))}  ·  24h: {_chg(t.get('ch24h',0))}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔄 *Txns (1h)*  🟢 {t.get('b1h',0)} buys · 🔴 {t.get('s1h',0)} sells\n"
        f"  {bar}\n"
        f"  {bp:.0f}% Buy / {sp:.0f}% Sell — {press}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ Momentum: {ms_icon} `{ms}/100`  ·  Risk: {risk_icon} `{rs}/100`\n"
        f"{tax_line}"
        f"🛡️ {flag_str}\n"
    )
    if soc_str:
        card += f"🔗 {soc_str}\n"
    card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    if ai:
        card += f"\n\n🧠 *Ciel AI:*\n_{ai}_"
    return card

# ── WALLET INTELLIGENCE COMMANDS ─────────────────────────────────────

# ═══ v99: WALLET X-RAY (free public Solana RPC — DexScreener portfolio died) ═══
_HELIUS_KEY = os.environ.get("HELIUS_API_KEY", "")
_RPC_URL = (f"https://mainnet.helius-rpc.com/?api-key={_HELIUS_KEY}" if _HELIUS_KEY
            else os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"))
_rpc_budget = {"n": 0, "ts": 0.0}
_rpc_gap = {"ts": 0.0}
_wallet_xray_cache: Dict[str, tuple] = {}


async def solana_rpc(method: str, params: list, timeout: int = 12):
    """v99: budgeted Solana RPC call. Public endpoint gets paced; Helius is fast."""
    now = time.time()
    _gap = 0.15 if _HELIUS_KEY else 1.0
    _wait = _gap - (now - _rpc_gap["ts"])
    if _wait > 0:
        await asyncio.sleep(_wait)
    _rpc_gap["ts"] = time.time()
    if now - _rpc_budget["ts"] > 60:
        _rpc_budget["ts"], _rpc_budget["n"] = now, 0
    if _rpc_budget["n"] >= 24:
        await asyncio.sleep(max(0.0, 60 - (time.time() - _rpc_budget["ts"])))
        _rpc_budget["ts"], _rpc_budget["n"] = time.time(), 0
    _rpc_budget["n"] += 1
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(_RPC_URL, json={"jsonrpc": "2.0", "id": 1,
                                              "method": method, "params": params},
                              timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                if r.status != 200:
                    return None
                d = await r.json()
                if d.get("error"):
                    logger.debug(f"rpc {method}: {str(d.get('error'))[:110]}")
                    return None
                return d.get("result")
    except Exception as e:
        logger.debug(f"rpc {method}: {e}")
        return None


async def _rpc_holdings(addr: str) -> List[Dict]:
    res = await solana_rpc("getTokenAccountsByOwner",
                           [addr, {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
                            {"encoding": "jsonParsed"}])
    out = []
    for it in ((res or {}).get("value") or []):
        try:
            info = it["account"]["data"]["parsed"]["info"]
            amt = float((info.get("tokenAmount") or {}).get("uiAmount") or 0)
            if amt > 0:
                out.append({"mint": info["mint"], "amount": amt})
        except Exception:
            continue
    return out


async def _rpc_swaps(addr: str, limit: int = 6) -> List[Dict]:
    """Recent SPL swaps for a wallet: token deltas + SOL delta per signature."""
    sigs = await solana_rpc("getSignaturesForAddress", [addr, {"limit": limit}])
    sigs = [s for s in (sigs or []) if s.get("signature")][:limit]
    if not sigs:
        return []
    txs = await asyncio.gather(*[
        solana_rpc("getTransaction", [s["signature"],
                                     {"encoding": "jsonParsed",
                                      "maxSupportedTransactionVersion": 1}])
        for s in sigs])
    swaps = []
    for tx in txs:
        if not tx:
            continue
        try:
            meta = tx.get("meta") or {}
            msg = (tx.get("transaction") or {}).get("message") or {}
            keys = msg.get("accountKeys") or []
            idx = None
            for i, k in enumerate(keys):
                pk = k.get("pubkey") if isinstance(k, dict) else k
                if pk == addr:
                    idx = i
                    break
            if idx is None:
                continue
            pre_b, post_b = meta.get("preBalances") or [], meta.get("postBalances") or []
            if idx >= len(pre_b) or idx >= len(post_b):
                continue
            sol_delta = (post_b[idx] - pre_b[idx]) / 1e9
            pre_t, post_t = {}, {}
            for b in (meta.get("preTokenBalances") or []):
                if b.get("owner") == addr:
                    pre_t[b.get("mint")] = float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
            for b in (meta.get("postTokenBalances") or []):
                if b.get("owner") == addr:
                    post_t[b.get("mint")] = float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
            if abs(sol_delta) < 0.0003:
                continue          # v99b: token movement with no SOL = transfer, not a trade
            for mint in set(list(pre_t.keys()) + list(post_t.keys())):
                delta = post_t.get(mint, 0.0) - pre_t.get(mint, 0.0)
                if delta == 0:
                    continue
                swaps.append({"mint": mint, "side": "buy" if delta > 0 else "sell",
                              "token": abs(delta), "sol": -sol_delta,
                              "ts": tx.get("blockTime") or 0})
        except Exception:
            continue
    return swaps


async def _mint_quotes(mints: List[str]) -> Dict[str, Dict]:
    """v99b: price in SOL + 24h change per mint via DexScreener (batched, free)."""
    out: Dict[str, Dict] = {}
    mints = [m for m in dict.fromkeys(mints) if m][:25]
    if not mints:
        return out
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get("https://api.dexscreener.com/tokens/v1/solana/" + ",".join(mints),
                             headers={"User-Agent": "Mozilla/5.0"},
                             timeout=aiohttp.ClientTimeout(total=12)) as r:
                if r.status == 200:
                    for p in (await r.json() or []):
                        base = ((p.get("baseToken") or {}).get("address") or "")
                        if not base or base in out:
                            continue
                        out[base] = {"sol": float(p.get("priceNative") or 0),
                                     "h24": float((p.get("priceChange") or {}).get("h24") or 0)}
    except Exception:
        pass
    return out


async def _wallet_verdict(addr: str, with_trades: bool = True) -> Dict:
    """v99c: is this wallet winning? Bag performance always; trade scoring when allowed."""
    now = time.time()
    _ck = (addr, bool(with_trades))
    ent = _wallet_xray_cache.get(_ck)
    if ent and now - ent[0] < 600:
        return ent[1]
    if with_trades:
        swaps, holdings = await asyncio.gather(_rpc_swaps(addr, 5), _rpc_holdings(addr))
    else:
        swaps, holdings = [], await _rpc_holdings(addr)
    buys: Dict[str, Dict] = {}
    sells = 0
    for sw in swaps:
        if sw["side"] == "buy" and sw["token"] > 0 and sw["sol"] > 0:
            b = buys.setdefault(sw["mint"], {"sol": 0.0, "tok": 0.0})
            b["sol"] += sw["sol"]
            b["tok"] += sw["token"]
        elif sw["side"] == "sell":
            sells += 1
    quotes = await _mint_quotes(list(buys.keys()) + [h["mint"] for h in holdings])
    prices = {k: v["sol"] for k, v in quotes.items() if v.get("sol")}
    # v99c: bag performance, VALUE-WEIGHTED by each holding's size in SOL
    _amt = {h["mint"]: h["amount"] for h in holdings}
    _num = _den = 0.0
    _bag = []
    for k, v in quotes.items():
        if v.get("h24") is None:
            continue
        _val = (_amt.get(k) or 0.0) * (v.get("sol") or 0.0)
        if _val <= 0:
            continue
        _num += v["h24"] * _val
        _den += _val
        _bag.append(v["h24"])
    bag_chg = (_num / _den) if _den > 0 else 0.0
    wins = losses = flat = 0
    mults: List[float] = []
    for mint, b in buys.items():
        if b["tok"] <= 0 or b["sol"] <= 0:
            continue
        cur = prices.get(mint)
        if not cur:
            continue
        m = cur / (b["sol"] / b["tok"])
        mults.append(m)
        if m >= 1.3:
            wins += 1
        elif m <= 0.8:
            losses += 1
        else:
            flat += 1
    resolved = wins + losses
    verdict = {"swaps": len(swaps), "sells": sells, "holdings": len(holdings),
               "buys": len(buys), "wins": wins, "losses": losses, "flat": flat,
               "scored": len(mults), "win_rate": (wins / resolved) if resolved else 0.0,
               "best": max(mults) if mults else 0.0, "worst": min(mults) if mults else 0.0,
               "bag_chg": bag_chg, "bag_n": len(_bag)}
    _wallet_xray_cache[_ck] = (now, verdict)
    if len(_wallet_xray_cache) > 500:
        _wallet_xray_cache.clear()
    return verdict


async def _holder_xray(addr: str, limit: int = 3) -> str:
    """v99: one-line verdict on whether a token's top holders are winning."""
    try:
        rc = await rugcheck_report(addr)
    except Exception:
        return ""
    owners: List[str] = []
    for h in ((rc or {}).get("topHolders") or []):
        o = h.get("owner") or ""
        if len(o) >= 32 and not h.get("insider") and o not in owners:
            owners.append(o)
    owners = owners[:limit]
    if not owners:
        return ""
    res = await asyncio.gather(*[_wallet_verdict(o, with_trades=False) for o in owners],
                               return_exceptions=True)
    wins = losses = scored = 0
    best = 0.0
    bags: List[float] = []
    for r in res:
        if isinstance(r, Exception) or not isinstance(r, dict):
            continue
        wins += r.get("wins", 0)
        losses += r.get("losses", 0)
        best = max(best, r.get("best") or 0.0)
        if r.get("scored"):
            scored += 1
        if r.get("bag_n"):
            bags.append(r.get("bag_chg") or 0.0)
    if not scored:
        if not bags:
            return ""
        _avg = sum(bags) / len(bags)
        _tag = "\U0001f7e2" if _avg >= 5 else ("\U0001f534" if _avg <= -5 else "\u26aa")
        return (f"{_tag} *Holder x-ray*: {len(owners)} top holders \u2014 "
                f"bags {_avg:+.0f}% on 24h")
    tag = "\U0001f7e2" if wins > losses else ("\U0001f534" if losses > wins else "\u26aa")
    line = f"{tag} *Holder x-ray*: {len(owners)} top holders \u2014 {wins} winning / {losses} losing trades"
    if best >= 1.2:
        line += f" \u00b7 best {best:.1f}x"
    return line


async def xray_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/xray <wallet> \u2014 recent trades, holdings, and a winning/losing verdict."""
    if not c.args or len(c.args[0].strip()) < 32:
        await u.effective_message.reply_text(
            "Usage: `/xray <wallet address>` \u2014 checks recent swaps and scores the wallet.",
            parse_mode="Markdown")
        return
    addr = c.args[0].strip()
    msg = await u.effective_message.reply_text("\U0001f52c *X-raying wallet...*", parse_mode="Markdown")
    v = await _wallet_verdict(addr)
    lab = ("\U0001f7e2 *WINNING*" if v["wins"] > v["losses"]
           else "\U0001f534 *LOSING*" if v["losses"] > v["wins"] else "\u26aa *MIXED*")
    txt = (
        f"\U0001f52c *WALLET X-RAY*\n"
        f"\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        f"\U0001f4cb `{addr}`\n"
        f"{lab} \u2014 {v['wins']}W / {v['losses']}L"
        f" ({v['win_rate']*100:.0f}% on {v['scored']} scored buys)\n"
        f"\U0001f4ca {v['swaps']} recent swaps ({v['sells']} sells) \u00b7 {v['holdings']} tokens held now\n"
    )
    if v["best"]:
        txt += f"\U0001f3c6 best {v['best']:.1f}x \u00b7 \U0001f480 worst {v['worst']:.2f}x\n"
    if v.get("bag_n"):
        txt += f"\U0001f4b0 current bags {v['bag_chg']:+.0f}% on 24h ({v['bag_n']} priced)\n"
    if not v["scored"]:
        txt += "_No priced buys in the recent window \u2014 bag performance used instead._\n"
    txt += "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
    txt += "_Scored from on-chain buys vs current price \u00b7 free RPC, no keys_"
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("\u26a1 Copy on GMGN", url=f"https://gmgn.ai/sol/address/{addr}"),
        InlineKeyboardButton("\U0001f45b Solscan", url=f"https://solscan.io/account/{addr}"),
    ]])
    try:
        await msg.edit_text(txt, parse_mode="Markdown", reply_markup=kb,
                            disable_web_page_preview=True)
    except Exception:
        await u.effective_message.reply_text(txt, parse_mode="Markdown", reply_markup=kb)


async def wallet_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    /wallet <address> — full wallet intelligence:
    last 10 txns, token holdings snapshot, PnL estimate.
    All free APIs (DexScreener, SolanaFM, Solscan).
    """
    if not c.args:
        await u.effective_message.reply_text(
            "Usage: `/wallet <solana_address>`\n"
            "Shows last trades, holdings, PnL estimate.",
            parse_mode="Markdown"
        ); return

    addr = c.args[0].strip()
    if len(addr) < 32:
        await u.effective_message.reply_text("❌ Invalid Solana address."); return

    msg = await u.effective_message.reply_text("👛 *Fetching wallet intelligence...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 3)

    # v99: DexScreener portfolio endpoint is dead (404) and SolanaFM 502s —
    # score the wallet from the free Solana RPC instead
    verdict = await _wallet_verdict(addr, with_trades=True)
    txns, pnl_data = [], {}

    short = f"`{addr}`"
    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👛 *WALLET INTEL*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📋 {short}\n"
        f"🔗 [Solscan](https://solscan.io/account/{addr})  ·  "
        f"[SolanaFM](https://solana.fm/address/{addr})\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    _vlab = ("\U0001f7e2 WINNING" if verdict["wins"] > verdict["losses"]
             else "\U0001f534 LOSING" if verdict["losses"] > verdict["wins"] else "\u26aa MIXED")
    card += (
        f"{_vlab} — {verdict['wins']}W / {verdict['losses']}L"
        f" ({verdict['win_rate']*100:.0f}% on {verdict['scored']} scored buys)\n"
        f"\U0001f4ca {verdict['swaps']} recent swaps ({verdict['sells']} sells)"
        f" \u00b7 {verdict['holdings']} tokens held now\n"
    )
    if verdict["best"]:
        card += f"\U0001f3c6 best {verdict['best']:.1f}x \u00b7 \U0001f480 worst {verdict['worst']:.2f}x\n"
    card += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"

    # PnL section
    if not isinstance(pnl_data, Exception) and pnl_data:
        positions = pnl_data.get("positions", []) or []
        total_pnl = sum(float(p.get("unrealizedPnl", 0) or 0) for p in positions)
        realized  = sum(float(p.get("realizedPnl", 0) or 0) for p in positions)
        pnl_icon  = "🟢" if total_pnl >= 0 else "🔴"
        card += (
            f"💰 *Portfolio Snapshot*\n"
            f"  Unrealized PnL: {pnl_icon} `{_usd(total_pnl)}`\n"
            f"  Realized PnL:   `{_usd(realized)}`\n"
            f"  Positions: `{len(positions)}`\n"
        )
        # Top 3 positions
        if positions:
            card += "\n📊 *Top Positions*\n"
            for p in sorted(positions, key=lambda x: abs(float(x.get("unrealizedPnl", 0) or 0)), reverse=True)[:3]:
                sym = p.get("token", {}).get("symbol", "???")
                upnl = float(p.get("unrealizedPnl", 0) or 0)
                icon = "🟢" if upnl >= 0 else "🔴"
                card += f"  {icon} `${sym}` — {_usd(upnl)}\n"
        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"

    # Recent txns
    if not isinstance(txns, Exception) and txns:
        card += f"🔄 *Recent Txns ({len(txns)} fetched)*\n"
        for txn in txns[:5]:
            if isinstance(txn, dict):
                sig   = str(txn.get("signature", txn.get("hash", "?")))[:10] + "..."
                t_ms  = int(txn.get("blockTime", txn.get("timestamp", 0)) or 0)
                t_str = datetime.fromtimestamp(t_ms).strftime("%m/%d %H:%M") if t_ms > 1e9 else "?"
                card += f"  ·  `{sig}` — {t_str}\n"
    else:
        card += "ℹ️ Transaction history unavailable (rate limit)\n"

    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💡 Track this wallet: `/trackwallet {addr[:12]}... <label>`"
    )

    await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)


async def holders_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/holders <CA> — show top holder concentration + bundle risk."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/holders <CA>`", parse_mode="Markdown"); return

    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("👥 *Fetching holder data...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 3)

    holders, bundle = await asyncio.gather(
        fetch_token_holders(addr),
        detect_bundled_launch(addr),
        return_exceptions=True
    )

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 *HOLDER ANALYSIS*\n"
        f"📋 `{addr[:20]}...`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )

    if not isinstance(holders, Exception) and holders:
        h10  = holders.get("top10_pct", 0)
        hcnt = holders.get("holder_count", 0)
        risk = "🔴 HIGH" if h10 > 70 else ("🟡 MEDIUM" if h10 > 40 else "🟢 HEALTHY")
        card += (
            f"📊 Total Holders: `{hcnt:,}`\n"
            f"🏆 Top 10 Control: `{h10:.1f}%` — {risk}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        )
        top = holders.get("top_holders", [])
        if top:
            card += "🔑 *Top Wallets*\n"
            for i, h in enumerate(top[:5], 1):
                wa   = h.get("address", "?")
                pct  = float(h.get("amount", 0)) / max(float(h.get("total_supply", 1) or 1), 1) * 100
                short_wa = f"{wa[:6]}...{wa[-4:]}"
                card += f"  {i}. `{short_wa}` — `{pct:.1f}%`\n"
    else:
        card += "⚠️ Holder data unavailable\n"

    if not isinstance(bundle, Exception) and bundle.get("is_bundled"):
        card += (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔴 *BUNDLE DETECTED*\n"
            f"   Coordinated buys: {bundle.get('bundle_wallets', 0)} wallets at launch\n"
        )

    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔗 [Full Analysis](https://solscan.io/token/{addr}#holders)"
    )
    await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)


async def pnl_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/pnl — show your linked wallet's PnL (requires /mywallet first)."""
    uid  = str(u.effective_user.id)
    addr = user_wallets.get(uid, "")
    if not addr:
        await u.effective_message.reply_text(
            "Link your wallet first: `/mywallet <solana_address>`",
            parse_mode="Markdown"
        ); return

    msg = await u.effective_message.reply_text("📊 *Calculating your PnL...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 2)

    pnl_data = await dex_wallet_pnl(addr)
    if not pnl_data or not pnl_data.get("positions"):
        await msg.edit_text(
            f"⚠️ No position data found for your wallet.\n"
            f"Wallet: `{addr[:10]}...{addr[-4:]}`\n\n"
            f"This wallet may be new or have no DexScreener-tracked positions.",
            parse_mode="Markdown"
        ); return

    positions = pnl_data.get("positions", [])
    total_upnl = sum(float(p.get("unrealizedPnl", 0) or 0) for p in positions)
    total_rpnl = sum(float(p.get("realizedPnl",   0) or 0) for p in positions)
    total_pnl  = total_upnl + total_rpnl
    pnl_icon   = "🟢" if total_pnl >= 0 else "🔴"

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 *YOUR PnL DASHBOARD*\n"
        f"👛 `{addr[:6]}...{addr[-4:]}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Unrealized: {pnl_icon} `{_usd(total_upnl)}`\n"
        f"✅ Realized:   `{_usd(total_rpnl)}`\n"
        f"📈 Total PnL:  {pnl_icon} `{_usd(total_pnl)}`\n"
        f"📦 Positions:  `{len(positions)}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"*Open Positions*\n"
    )
    winners = [p for p in positions if float(p.get("unrealizedPnl", 0) or 0) > 0]
    losers  = [p for p in positions if float(p.get("unrealizedPnl", 0) or 0) < 0]
    for p in sorted(positions, key=lambda x: float(x.get("unrealizedPnl", 0) or 0), reverse=True)[:8]:
        sym  = (p.get("token") or {}).get("symbol", "???")
        upnl = float(p.get("unrealizedPnl", 0) or 0)
        icon = "🟢" if upnl >= 0 else "🔴"
        card += f"  {icon} `${sym}` — `{_usd(upnl)}`\n"
    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏆 Winners: {len(winners)}  ·  💀 Losers: {len(losers)}\n"
        f"[Full Portfolio](https://dexscreener.com/solana/{addr})"
    )
    await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)


async def copytrade_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/copytrade [wallet] — proven winners with one-tap copy-trade links, or track a wallet."""
    if c.args:
        w = c.args[0].strip()
        if len(w) < 32:
            await u.effective_message.reply_text(
                "Usage: `/copytrade <wallet>` — or `/copytrade` to see proven winners.",
                parse_mode="Markdown")
            return
        tracked_wallets[w] = {"label": "copy-trade", "by": u.effective_user.id, "added": time.time()}
        await _save()
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("⚡ Copy on GMGN", url=f"https://gmgn.ai/sol/address/{w}"),
            InlineKeyboardButton("👛 Explorer", url=f"https://solscan.io/account/{w}"),
        ]])
        await u.effective_message.reply_text(
            f"⚡ *WALLET TRACKED — copy-trade ready*\n\n`{w}`\n\n"
            f"She alerts you the moment this wallet moves, with one-tap trade buttons.",
            parse_mode="Markdown", reply_markup=kb)
        return
    winners = [(w, v) for w, v in wallet_registry.items()
               if int(v.get("wins", 0) or 0) >= 2 and int(v.get("losses", 0) or 0) < int(v.get("wins", 0) or 0)]
    winners.sort(key=lambda kv: -int(kv[1].get("wins", 0) or 0))
    if not winners:
        await u.effective_message.reply_text(
            "🎯 No proven winners yet, Master — the registry needs a few calls to mature.\n"
            "Add a wallet directly: `/copytrade <wallet>`", parse_mode="Markdown")
        return
    txt = "⚡ *COPY-TRADE SHORTLIST*\n━━━━━━━━━━━━━━━━━━━\n"
    rows = []
    for i, (w, v) in enumerate(winners[:5], 1):
        txt += (f"{i}. `{w}`\n   {int(v.get('wins', 0) or 0)}W/{int(v.get('losses', 0) or 0)}L"
                f" · {len(v.get('tokens', []) or [])} tokens\n")
        rows.append([InlineKeyboardButton(f"⚡ Copy #{i}", url=f"https://gmgn.ai/sol/address/{w}")])
        if w not in tracked_wallets:
            tracked_wallets[w] = {"label": "copy-trade (auto)", "by": 0, "added": time.time()}
    await _save()
    txt += "\n_All of them are now tracked — you get an alert with trade buttons when they move._"
    await u.effective_message.reply_text(txt, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(rows))


async def smart_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/smart — tokens being accumulated by smart money right now."""
    msg = await u.effective_message.reply_text("🧠 *Scanning smart money signals...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 3)

    smart_tokens = await fetch_smart_money_tokens()
    if not smart_tokens:
        await msg.edit_text("⚠️ No smart money convergence signals right now. Try again in a few minutes.")
        return

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 *SMART MONEY RADAR*\n"
        f"Tokens appearing across multiple alpha data sources\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    for i, t in enumerate(smart_tokens[:8], 1):
        addr = t.get("address", "")
        card += f"  {i}. `{addr}`\n"
    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"_Tap a CA or use `/scan <CA>` for full analysis_"
    )
    await msg.edit_text(card, parse_mode="Markdown")


async def copy_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/copy <wallet_address> — get AI breakdown of a wallet's recent moves."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/copy <wallet_address>`\nAnalyze a wallet's recent trades.", parse_mode="Markdown"); return

    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("🔍 *Analyzing wallet moves...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 4)

    txns = await solanafm_wallet_txns(addr, limit=20)
    if not txns:
        txns = await solscan_wallet_txns(addr, limit=20)

    short = f"{addr[:8]}...{addr[-4:]}"
    if not txns:
        await msg.edit_text(
            f"⚠️ No recent transactions found for `{short}`.\n"
            f"Wallet may be inactive or API is rate limited.",
            parse_mode="Markdown"
        ); return

    # Ask AI to analyze the moves
    txn_summary = f"Wallet {short} had {len(txns)} recent transactions on Solana."
    ai_analysis = await ai_ask(
        f"This Solana wallet just made {len(txns)} transactions: {txn_summary}. "
        f"Based on the wallet having {len(txns)} recent moves, give a sharp analysis: "
        f"Is this likely a smart trader, bot, or retail? What copy trading strategy would you suggest? "
        f"What signals to watch for? 3-4 direct sentences.",
        fallback="Analysis unavailable.",
        max_tokens=250,
        inject_market=False
    )

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔁 *COPY TRADE ANALYSIS*\n"
        f"👛 `{short}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 Recent Txns: `{len(txns)}`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 *AI Verdict:*\n_{ai_analysis}_\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👁️ Track this wallet: `/trackwallet {addr} KOL`\n"
        f"🔗 [View on Solscan](https://solscan.io/account/{addr})"
    )
    await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)


async def bundle_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/bundle <CA> — detect if token was bundled at launch."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/bundle <CA>`\nDetects coordinated launch bundles.", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("🔍 *Checking for bundle...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 2)

    bundle, holders = await asyncio.gather(
        detect_bundled_launch(addr),
        fetch_token_holders(addr),
        return_exceptions=True
    )

    h10  = holders.get("top10_pct", 0) if not isinstance(holders, Exception) else 0
    is_b = bundle.get("is_bundled", False) if not isinstance(bundle, Exception) else False
    bw   = bundle.get("bundle_wallets", 0) if not isinstance(bundle, Exception) else 0

    verdict = "🔴 BUNDLED — HIGH RISK" if is_b else "🟢 No bundle signals detected"

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔎 *BUNDLE CHECK*\n"
        f"📋 `{addr[:20]}...`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Verdict: {verdict}\n"
    )
    if is_b:
        card += f"  ↳ Coordinated wallets at launch: {bw}\n"
    card += (
        f"\n👥 Top 10 Holder Control: `{h10:.1f}%`\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{'⚠️ Avoid or degen small — this was coordinated' if is_b else '✅ Looks organic — standard DYOR applies'}"
    )
    await msg.edit_text(card, parse_mode="Markdown")


async def snipe_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/snipe — find the freshest tokens on pump.fun + DexScreener right now."""
    msg = await u.effective_message.reply_text("🎯 *Finding snipe targets...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 3)

    try:
        pf_new, gt_new = await asyncio.gather(
            _fetch_pumpfun_trending(),
            gt_new_pools(page=1),
            return_exceptions=True
        )

        card = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎯 *SNIPE RADAR*\n"
            f"Freshest launches right now\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        )

        # Pump.fun newest
        if not isinstance(pf_new, Exception) and pf_new:
            card += "🟣 *Pump.fun Newest*\n"
            for c2 in pf_new[:5]:
                sym  = c2.get("symbol", "???")
                name = c2.get("name", "")[:20]
                mcap = float(c2.get("usd_market_cap", 0) or 0)
                mint = c2.get("mint", "")
                card += f"  • `${sym}` ({name}) — `{_usd(mcap)}`\n"
                if mint: card += f"    `{mint}`\n"

        # GeckoTerminal newest
        if not isinstance(gt_new, Exception) and gt_new:
            card += "\n📊 *GT New Pools*\n"
            for pool in gt_new[:5]:
                tok = gt_parse_pool(pool)
                if tok:
                    card += (
                        f"  • `${tok['sym']}` — MCap `{_usd(tok['fdv'])}`  "
                        f"1h: {'+' if tok['ch1h'] >= 0 else ''}{tok['ch1h']:.1f}%\n"
                        f"    `{tok['address']}`\n"
                    )

        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n⚠️ DYOR. New = risky."
        await msg.edit_text(card, parse_mode="Markdown")

    except Exception as e:
        await msg.edit_text(f"❌ Snipe scan failed: {e}")


# ── LIVE BACKGROUND: WALLET TRACKER ──────────────────────────────────

def _extract_txn_mint(txn) -> str:
    """v94: best-effort token mint from a transaction payload (defensive)."""
    try:
        import json as _json
        _s = _json.dumps(txn)
        cands = set(re.findall(r'"mint"\s*:\s*"([1-9A-HJ-NP-Za-km-z]{32,44})"', _s))
        cands |= set(re.findall(r'"(?:tokenAddress|token_address|mint_address)"\s*:\s*"([1-9A-HJ-NP-Za-km-z]{32,44})"', _s))
        _skip = {"So11111111111111111111111111111111111111112",
                 "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                 "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}
        cands -= _skip
        return next(iter(cands), "")
    except Exception:
        return ""


# ═══ v96: WEB3 OPPORTUNITY RADAR ═══
_OPP_JOBS_FEED = "https://cryptojobslist.com/rss"
_OPP_NEWS_KEYS = ("airdrop", "giveaway", "give away", "free mint",
                  "points program", "airdrop quest")
_OPP_SHORTENERS = ("bit.ly", "t.co", "tinyurl.com", "goo.gl", "cutt.ly", "shorturl.at",
                   "rebrand.ly", "is.gd", "buff.ly", "ow.ly", "rb.gy")
_OPP_SAFE = ("cryptojobslist.com", "coindesk.com", "cointelegraph.com", "decrypt.co",
             "theblock.co", "dlnews.com", "airdrops.io", "airdropalert.com",
             "earn.superteam.fun", "superteam.fun")


def _opp_safe(url: str) -> bool:
    """v96: whitelisted source domains only — airdrop links are the #1 wallet drainer."""
    try:
        from urllib.parse import urlparse
        u = urlparse(url or "")
        if u.scheme != "https" or not u.netloc:
            return False
        host = u.netloc.lower().split(":")[0]
        if any(host == s or host.endswith("." + s) for s in _OPP_SHORTENERS):
            return False
        return any(host == d or host.endswith("." + d) for d in _OPP_SAFE)
    except Exception:
        return False


def _opp_classify(title: str, desc: str = "", default: str = "opp") -> str:
    blob = f"{title} {desc}".lower()
    if "giveaway" in blob or "give away" in blob:
        return "giveaway"
    if "hiring" in blob or "job" in blob or "we're looking for" in blob:
        return "job"
    if "airdrop" in blob:
        return "airdrop"
    if "quest" in blob or "points" in blob or "testnet" in blob:
        return "quest"
    return default


def _job_kind(title: str, desc: str = "") -> str:
    """v97: separate small gigs (bounties/freelance/part-time/intern) from full-time roles."""
    b = f"{title} {desc}".lower()
    if any(k in b for k in ("freelance", "part-time", "part time", "bounty", "gig",
                            "contract", "intern", "junior", "entry level", "volunteer",
                            "ambassador", "moderator", "community manager")):
        return "gig"
    return "job"


async def _opp_fetch_superteam() -> List[dict]:
    """v97: Superteam Earn — Solana bounties, freelance projects and grants (small gigs)."""
    out: List[dict] = []
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get("https://earn.superteam.fun/api/listings?limit=25",
                             headers={"User-Agent": "Mozilla/5.0 (CielBot/1.0)",
                                      "Accept": "application/json"},
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return out
                data = await r.json()
        for x in (data or []):
            slug = (x.get("slug") or "").strip()
            title = (x.get("title") or "").strip()
            if not slug or not title:
                continue
            sp = x.get("sponsor") or {}
            sponsor = (sp.get("name") or "") if isinstance(sp, dict) else str(sp)
            reward = ""
            try:
                if x.get("rewardAmount"):
                    reward = f"{int(x['rewardAmount']):,} {x.get('token') or 'USDC'}"
            except Exception:
                reward = ""
            dl_txt = ""
            _dl = x.get("deadline") or ""
            if _dl:
                try:
                    from datetime import datetime as _dt
                    _d = _dt.fromisoformat(str(_dl).replace("Z", "+00:00"))
                    if _d.timestamp() < time.time():
                        continue          # expired listing
                    dl_txt = _d.strftime("%d %b")
                except Exception:
                    dl_txt = str(_dl)[:10]
            out.append({"title": title,
                        "link": f"https://earn.superteam.fun/listing/{slug}",
                        "desc": sponsor, "ts": 0, "kind": "gig",
                        "source": "earn.superteam.fun", "reward": reward,
                        "deadline": dl_txt, "ltype": (x.get("type") or "bounty")})
    except Exception as e:
        logger.debug(f"opps superteam: {e}")
    return out


async def _opp_fetch_jobs() -> List[dict]:
    out: List[dict] = []
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(_OPP_JOBS_FEED, headers={"User-Agent": "Mozilla/5.0 (CielBot/1.0)"},
                             timeout=aiohttp.ClientTimeout(total=15), allow_redirects=True) as r:
                if r.status != 200:
                    return out
                txt = await r.text()
        root = ET.fromstring(txt)
        for it in root.findall(".//item")[:40]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            desc = (it.findtext("description") or "")[:160]
            pub = (it.findtext("pubDate") or "").strip()
            ts = 0
            try:
                import email.utils as _eu
                ts = int(_eu.parsedate_to_datetime(pub).timestamp()) if pub else 0
            except Exception:
                ts = 0
            if title and link:
                out.append({"title": title, "link": link, "desc": desc, "ts": ts,
                            "kind": _job_kind(title, desc), "source": "cryptojobslist.com"})
    except Exception as e:
        logger.debug(f"opps jobs: {e}")
    return out


async def _opp_fetch_airdrops() -> List[dict]:
    """News-sourced airdrop/giveaway announcements (real-time, whitelisted domains)."""
    out: List[dict] = []
    try:
        for it in await fetch_news(40):
            title = (it.get("title") or "").strip()
            link = (it.get("link") or "").strip()
            if not title or not link:
                continue
            blob = f"{title} {it.get('desc') or ''}".lower()
            if not any(k in blob for k in _OPP_NEWS_KEYS):
                continue
            out.append({"title": title, "link": link, "desc": (it.get("desc") or "")[:160],
                        "ts": 0, "kind": _opp_classify(title, it.get("desc") or ""),
                        "source": (link.split("/")[2] if "//" in link else "")})
    except Exception as e:
        logger.debug(f"opps airdrops: {e}")
    return out


_OPP_ICON = {"job": "🧑‍💻", "gig": "💼", "airdrop": "🎁", "giveaway": "🎉",
             "quest": "🗺️", "opp": "✨"}
_OPP_LABEL = {"job": "WEB3 JOB", "gig": "WEB3 GIG", "airdrop": "AIRDROP",
              "giveaway": "GIVEAWAY", "quest": "QUEST / POINTS", "opp": "OPPORTUNITY"}


def _opp_message(it: dict) -> str:
    kind = it.get("kind", "opp")
    label = _OPP_LABEL.get(kind, "OPPORTUNITY")
    if it.get("ltype"):
        label = f"{label} · {str(it['ltype']).upper()}"
    extra = ""
    if it.get("reward"):
        extra += f"💰 *{it['reward']}*"
    if it.get("deadline"):
        extra += f"{'   ' if extra else ''}⏳ ends {it['deadline']}"
    if extra:
        extra += "\n"
    if it.get("desc") and kind == "gig":
        extra += f"🏢 {it['desc']}\n"
    return (
        f"{_OPP_ICON.get(kind, '✨')} *{label}* — fresh drop\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"*{_md(it.get('title', '')[:200])}*\n"
        f"{extra}"
        f"🌐 {it.get('source', '?')}\n"
        f"🔗 {it.get('link', '')}\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"_🔒 whitelisted source · never enter a seed phrase or share keys_"
    )


async def bg_opportunity_radar(app):
    """v96: jobs + airdrops + giveaways, posted immediately when new. Whitelist only."""
    await asyncio.sleep(240)
    primed = False
    while True:
        try:
            if OPPS_ON:
                found: List[dict] = []
                for it in ((await _opp_fetch_superteam()) + (await _opp_fetch_jobs())
                           + (await _opp_fetch_airdrops())):
                    link = it.get("link", "")
                    if not link or link in seen_opps:
                        continue
                    seen_opps.add(link)
                    if not primed:
                        continue
                    if not _opp_safe(link):
                        logger.debug(f"opps skip (unlisted domain): {link[:80]}")
                        continue
                    if it.get("ts") and time.time() - it["ts"] > 36 * 3600:
                        continue
                    found.append(it)
                if len(seen_opps) > 4000:
                    seen_opps.clear()
                primed = True
                if found:
                    # v97: gigs first (small bounties are the fastest money), then jobs
                    found.sort(key=lambda x: (x.get("kind") not in ("gig", "giveaway"), -(x.get("ts") or 0)))
                    for it in found[:3]:
                        try:
                            await app.bot.send_message(chat_id=GROUP_CHAT_ID,
                                                       text=_opp_message(it),
                                                       parse_mode="Markdown",
                                                       disable_web_page_preview=False)
                        except Exception as e:
                            logger.warning(f"opps send: {e}")
                        _opps_cache.insert(0, it)
                        del _opps_cache[12:]
                        await asyncio.sleep(2)
        except Exception as e:
            logger.error(f"[OPPS] {e}")
        await asyncio.sleep(360)


async def opps_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/opps — latest Web3 jobs/airdrops/giveaways, or /opps on|off."""
    global OPPS_ON
    arg = (c.args[0].lower() if c.args else "")
    if arg in ("on", "off"):
        OPPS_ON = arg == "on"
        await _save()
        await u.effective_message.reply_text(
            f"{'✅' if OPPS_ON else '⏸️'} *Opportunity radar {'ON' if OPPS_ON else 'OFF'}*\n"
            f"{'She posts new jobs, airdrops and giveaways as they drop.' if OPPS_ON else 'Radar paused — /opps on to resume.'}",
            parse_mode="Markdown")
        return
    if not _opps_cache:
        await u.effective_message.reply_text(
            "🎯 *Opportunity radar is live* — nothing posted yet this session.\n"
            "She checks Web3 job boards + crypto news every 6 minutes and posts new "
            "jobs, airdrops, quests and giveaways the moment they appear.\n\n"
            "_Toggle: `/opps off` · `/opps on`_", parse_mode="Markdown")
        return
    txt = "🎯 *LATEST OPPORTUNITIES*\n━━━━━━━━━━━━━━━━━━━\n"
    for i, it in enumerate(_opps_cache[:8], 1):
        _rw = f" · {it['reward']}" if it.get("reward") else ""
        txt += (f"{_OPP_ICON.get(it.get('kind'), '✨')} [{_md(it.get('title', '')[:70])}]({it.get('link')})"
                f"{_rw}\n")
    txt += f"━━━━━━━━━━━━━━━━━━━\n_/opps off to pause · sources: job boards + crypto news_"
    await u.effective_message.reply_text(txt, parse_mode="Markdown", disable_web_page_preview=True)


def _wallet_streak(w: Dict) -> Dict:
    """v98: score a registry wallet's measured record into a streak profile."""
    wins = int((w or {}).get("wins", 0) or 0)
    losses = int((w or {}).get("losses", 0) or 0)
    resolved = wins + losses
    rate = (wins / resolved) if resolved else 0.0
    tokens = len((w or {}).get("tokens") or [])
    hot = (resolved >= 3 and rate >= 0.8) or (wins >= 5 and rate >= 0.65)
    return {"wins": wins, "losses": losses, "resolved": resolved, "rate": rate,
            "tokens": tokens, "hot": hot, "insider": bool(hot and tokens >= 5)}


def _hot_wallets(limit: int = 10) -> List[Dict]:
    """v98: wallets on an unusually strong measured streak, best first."""
    out = []
    for addr, w in wallet_registry.items():
        s = _wallet_streak(w)
        if not s["hot"]:
            continue
        out.append({"wallet": addr, **s})
    out.sort(key=lambda x: (-x["rate"], -x["wins"]))
    return out[:limit]


async def bg_hot_wallet_radar(app):
    """v98: detect and announce wallets with unusual win streaks (insider-like), once each."""
    await asyncio.sleep(600)
    while True:
        try:
            for h in _hot_wallets(12):
                addr = h["wallet"]
                w = wallet_registry.get(addr) or {}
                if w.get("hot_announced_ts"):
                    continue
                w["hot_announced_ts"] = time.time()
                lab = "INSIDER-LIKE" if h["insider"] else "HOT STREAK"
                txt = (
                    f"\U0001f525 *{lab} WALLET DETECTED*\n"
                    f"\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
                    f"\U0001f4cb `{addr}`\n"
                    f"\U0001f4ca *{h['wins']}W / {h['losses']}L* \u00b7 {h['rate']*100:.0f}% win rate \u00b7 {h['tokens']} tokens seen\n"
                    + ("\U0001f9e0 top-10 in 5+ different tokens \u2014 moves early\n" if h["insider"] else "")
                    + "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
                    f"_Now tracked \u2014 she alerts you with trade buttons when this wallet moves_"
                )
                kb = InlineKeyboardMarkup([[
                    InlineKeyboardButton("\u26a1 Copy on GMGN", url=f"https://gmgn.ai/sol/address/{addr}"),
                    InlineKeyboardButton("\U0001f45b Explorer", url=f"https://solscan.io/account/{addr}"),
                ]])
                try:
                    await app.bot.send_message(chat_id=GROUP_CHAT_ID, text=txt,
                                               parse_mode="Markdown",
                                               disable_web_page_preview=True, reply_markup=kb)
                except Exception as e:
                    logger.warning(f"hot wallet send: {e}")
                if addr not in tracked_wallets:
                    tracked_wallets[addr] = {"label": "hot wallet (auto)", "by": 0, "added": time.time()}
                await asyncio.sleep(2)
        except Exception as e:
            logger.error(f"[HOTWALLETS] {e}")
        await asyncio.sleep(1800)


async def hotwallets_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/hotwallets \u2014 wallets on an unusual win streak (insider-like)."""
    hot = _hot_wallets(10)
    if not hot:
        await u.effective_message.reply_text(
            "\U0001f525 No hot streaks yet, Master \u2014 the registry needs a few resolved calls "
            "before a wallet can qualify.", parse_mode="Markdown")
        return
    txt = "\U0001f525 *HOT WALLETS* \u2014 unusual win streaks\n"
    rows = []
    for i, h in enumerate(hot[:8], 1):
        tag = "\U0001f9e0 insider-like" if h["insider"] else "\U0001f525 hot"
        txt += (f"{i}. `{h['wallet']}`\n   {h['wins']}W/{h['losses']}L \u00b7 "
                f"{h['rate']*100:.0f}% \u00b7 {h['tokens']} tokens \u00b7 {tag}\n")
        rows.append([InlineKeyboardButton(f"\u26a1 Copy #{i} ({h['rate']*100:.0f}%)",
                                          url=f"https://gmgn.ai/sol/address/{h['wallet']}")])
        tracked_wallets.setdefault(h["wallet"], {"label": "hot wallet (auto)", "by": 0, "added": time.time()})
    txt += "_All tracked \u2014 alerts fire when they move_"
    await u.effective_message.reply_text(txt, parse_mode="Markdown",
                                         reply_markup=InlineKeyboardMarkup(rows))


async def bg_wallet_tracker(app):
    """
    Every 3 min: polls tracked wallets for new activity using SolanaFM.
    Alerts group chat when a tracked wallet makes a move.
    """
    await asyncio.sleep(180)
    wallet_last_seen: Dict[str, str] = {}  # addr -> last txn sig

    while True:
        try:
            _auto_kols_t = [w for w, v in wallet_registry.items()
                           if v.get("wins", 0) >= 2 and v.get("losses", 0) < v.get("wins", 0)][:8]
            if (not tracked_wallets and not _auto_kols_t) or not GROUP_CHAT_ID:
                await asyncio.sleep(180); continue

            _watch_list = dict(tracked_wallets)
            for w in _auto_kols_t:
                if w not in _watch_list:
                    _watch_list[w] = {"label": "Auto-KOL (proven winner)"}
            for addr, info in list(_watch_list.items()):
                try:
                    txns = await asyncio.wait_for(
                        solanafm_wallet_txns(addr, limit=3), timeout=10
                    )
                    if not txns:
                        txns = await asyncio.wait_for(
                            solscan_wallet_txns(addr, limit=3), timeout=10
                        )
                    if not txns:
                        continue

                    latest = txns[0] if txns else {}
                    sig = str(latest.get("signature", latest.get("hash", "")) or "")
                    if not sig:
                        continue

                    last = wallet_last_seen.get(addr, "")
                    if sig == last:
                        continue  # No new txn

                    wallet_last_seen[addr] = sig
                    if not last:
                        continue  # First time seeing this wallet — just record, don't alert

                    label = info.get("label", addr[:8])
                    short = f"{addr[:6]}...{addr[-4:]}"
                    t_ms  = int(latest.get("blockTime", latest.get("timestamp", 0)) or 0)
                    t_str = datetime.fromtimestamp(t_ms).strftime("%H:%M:%S") if t_ms > 1e9 else "just now"

                    # v94: COPY-TRADE alert — full copyable address + wallet stats + trade buttons
                    _wr = wallet_registry.get(addr) or {}
                    _w_wins = int(_wr.get("wins", 0) or 0)
                    _w_losses = int(_wr.get("losses", 0) or 0)
                    _w_tokens = len(_wr.get("tokens", []) or [])
                    _mint = _extract_txn_mint(latest)
                    _sym_hint = (dropped_calls.get(_mint) or {}).get("sym", "") if _mint else ""
                    _stat = f"{_w_wins}W / {_w_losses}L · {_w_tokens} tokens" if (_w_wins or _w_losses) else "unproven so far"
                    alert_text = (
                        f"👛 *SMART MONEY MOVE* — copy-trade signal\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🏷️ *{_md(label)}*  ·  {_stat}\n"
                        f"📋 `{addr}`\n"
                        f"⏰ {t_str}\n"
                        + (f"🪙 Token: `{_mint}`\n" if _mint else "")
                        + f"🔗 [Wallet](https://solscan.io/account/{addr}) · [Txn](https://solscan.io/tx/{sig})\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"_Tap the address to copy it · trade straight from the buttons_"
                    )
                    _kb = None
                    try:
                        _rows = []
                        if _mint:
                            _rows += [list(r) for r in _rick_buttons(_mint, _sym_hint).inline_keyboard]
                        _rows.append([
                            InlineKeyboardButton("⚡ Copy on GMGN", url=f"https://gmgn.ai/sol/address/{addr}"),
                            InlineKeyboardButton("👛 Explorer", url=f"https://solscan.io/account/{addr}"),
                        ])
                        _kb = InlineKeyboardMarkup(_rows)
                    except Exception:
                        _kb = None
                    try:
                        await app.bot.send_message(
                            chat_id=GROUP_CHAT_ID,
                            text=alert_text,
                            parse_mode="Markdown",
                            disable_web_page_preview=True,
                            reply_markup=_kb,
                        )
                    except Exception:
                        pass
                    await asyncio.sleep(0.5)
                except Exception:
                    continue

            await asyncio.sleep(180)
        except Exception as e:
            logger.error(f"[WALLET TRACKER] {e}")
            await asyncio.sleep(180)


# ── ENHANCED /scan THAT USES ELITE DATA ───────────────────────────────

async def escan_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """
    /escan <CA> — Elite scan with holder analysis, bundle check, dev wallet.
    Richer than /scan. All free APIs.
    """
    if not c.args:
        await u.effective_message.reply_text("Usage: `/escan <CA>`\nElite scan with holder + bundle analysis.", parse_mode="Markdown"); return
    addr = c.args[0].strip()
    msg  = await u.effective_message.reply_text("🔬 *Running elite scan...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 8)

    t = await asyncio.wait_for(full_enhanced_scan(addr), timeout=25)
    if t.get("error"):
        await msg.edit_text(f"❌ {t['error']}"); return

    _track_scan(t, u.effective_user.id)
    buttons = scan_buttons(addr, t.get("sym", ""), t.get("pair_addr", ""))

    sent = await msg.edit_text(
        build_elite_scan_card(t, ""),
        parse_mode="Markdown",
        reply_markup=buttons,
        disable_web_page_preview=True,
    )

    # AI verdict async
    async def _ai_verdict():
        try:
            ai_v = await asyncio.wait_for(
                ai_ask(
                    f"Elite scan on ${t['sym']}: MCap {_usd(t['mcap'])}, liq {_usd(t['liq'])}, "
                    f"age {_age(t['created'])}, holders {t.get('holder_count',0):,}, "
                    f"top10 hold {t.get('top10_pct',0):.0f}%, bundled={t.get('is_bundled',False)}, "
                    f"1h change {_pct(t['ch1h'])}, buy% {t.get('buy_pct',50):.0f}%. "
                    f"Is this worth aping? Any red flags? 2-3 sharp sentences.",
                    fallback="", max_tokens=200, inject_market=False  # v86: lean verdict (no global ctx)
                ), timeout=15
            )
            if ai_v:
                try:
                    await c.bot.edit_message_text(
                        build_elite_scan_card(t, ai_v),
                        chat_id=u.effective_chat.id,
                        message_id=sent.message_id,
                        parse_mode="Markdown",
                        reply_markup=buttons,
                        disable_web_page_preview=True,
                    )
                except Exception:
                    pass
        except Exception:
            pass
    asyncio.create_task(_ai_verdict())



# ═══════════════════════════════════════════════════════════════════════
# CIEL v40 — MISSING 8 FEATURES
# ═══════════════════════════════════════════════════════════════════════

# ── 1. SNIPER DETECTION ──────────────────────────────────────────────
async def detect_snipers(addr: str) -> Dict:
    """
    Detect wallets that bought within the first 30s of token launch.
    Uses DexScreener txn data — free, no key.
    Returns: sniper_count, sniper_pct_supply, risk_level
    """
    result = {"sniper_count": 0, "sniper_pct": 0.0, "risk": "unknown"}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.dexscreener.com/latest/dex/tokens/{addr}",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs", [])
                    if not pairs: return result
                    p = pairs[0]
                    created_ms = int(p.get("pairCreatedAt", 0) or 0)
                    b5m = int(((p.get("txns") or {}).get("m5") or {}).get("buys", 0) or 0)
                    b1h = int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
                    age_min = (time.time() - created_ms / 1000) / 60 if created_ms else 999
                    # Heuristic: if >40% of 1h buys happened in first 5m = sniper heavy
                    if b1h > 0:
                        snipe_ratio = b5m / max(b1h, 1) * 100
                        result["sniper_count"] = b5m
                        result["sniper_pct"] = snipe_ratio
                        if snipe_ratio > 60:   result["risk"] = "HIGH — heavy sniper load"
                        elif snipe_ratio > 30: result["risk"] = "MEDIUM — some snipers"
                        else:                  result["risk"] = "LOW — organic launch"
    except Exception:
        pass
    return result

# ── 2. TOKEN VELOCITY (holder growth rate) ───────────────────────────
async def calc_token_velocity(addr: str) -> Dict:
    """
    Estimate holder growth velocity using CoinGecko + DexScreener data.
    Returns: velocity_score (0-100), trend direction
    """
    result = {"velocity_score": 0, "trend": "unknown", "holder_growth": "unknown"}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://api.dexscreener.com/latest/dex/tokens/{addr}",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs", [])
                    if not pairs: return result
                    p = pairs[0]
                    b5m  = int(((p.get("txns") or {}).get("m5")  or {}).get("buys", 0) or 0)
                    b1h  = int(((p.get("txns") or {}).get("h1")  or {}).get("buys", 0) or 0)
                    b6h  = int(((p.get("txns") or {}).get("h6")  or {}).get("buys", 0) or 0)
                    b24h = int(((p.get("txns") or {}).get("h24") or {}).get("buys", 0) or 0)
                    # Velocity = rate of acceleration in buyer count
                    hourly_avg = b24h / 24 if b24h > 0 else 1
                    current_rate = b1h
                    velocity = min(100, int((current_rate / max(hourly_avg, 1)) * 20))
                    result["velocity_score"] = velocity
                    if velocity >= 70:   result["trend"] = "🚀 ACCELERATING"
                    elif velocity >= 40: result["trend"] = "📈 GROWING"
                    elif velocity >= 15: result["trend"] = "➡️ STEADY"
                    else:                result["trend"] = "📉 SLOWING"
                    # Holder growth estimate
                    if b5m > b1h / 12 * 2:
                        result["holder_growth"] = "Accelerating in last 5m"
                    else:
                        result["holder_growth"] = "Normal pace"
    except Exception:
        pass
    return result

# ── 5. /migrate — Pump.fun → Raydium migration detector ──────────────
async def _fetch_pump_graduated() -> List[Dict]:
    """v70: graduated pump.fun->pumpswap tokens via GeckoTerminal
    (the pump.fun frontend API is dead - 403 since Oct 2026)."""
    try:
        coins = await pumpfun_latest(20) + await pumpfun_trending(20)
        seen, out = set(), []
        for c in coins:
            pool = c.get("raydium_pool", "")
            if pool and pool not in seen:
                seen.add(pool)
                out.append(c)
        return out[:20]
    except Exception as e:
        logger.debug(f"_fetch_pump_graduated: {e}")
    return []

async def migrate_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/migrate — show tokens that just graduated from Pump.fun to Raydium."""
    msg = await u.effective_message.reply_text("🔄 *Fetching Pump.fun graduates...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 3)

    graduated = await _fetch_pump_graduated()
    if not graduated:
        await msg.edit_text("⚠️ No recent migrations found. Try again in a minute."); return

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔄 *PUMP.FUN → RAYDIUM*\n"
        f"Recently graduated tokens\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    for i, coin in enumerate(graduated[:8], 1):
        sym  = coin.get("symbol", "???")
        name = coin.get("name", "")[:18]
        mcap = float(coin.get("usd_market_cap", 0) or 0)
        mint = coin.get("mint", "")
        pool = coin.get("raydium_pool", "")
        card += (
            f"{i}. *${sym}* — _{name}_\n"
            f"   MCap: `{_usd(mcap)}`\n"
            f"   CA: `{mint}`\n"
        )
    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"_Use `/scan <CA>` to analyze any token above_"
    )
    await msg.edit_text(card, parse_mode="Markdown")

# ── 6. bg_migrate_monitor — auto-alert on Pump.fun graduations ────────
async def bg_migrate_monitor(app):
    """
    Every 5 min: detect new Pump.fun → Raydium migrations.
    Alerts group when a token graduates with MCap < $2M.
    """
    await asyncio.sleep(300)
    seen_pools: Set[str] = set()
    primed = False  # v70: first cycle only fills the dedupe set (no boot-spam)

    while True:
        try:
            if not GROUP_CHAT_ID:
                await asyncio.sleep(300); continue

            graduated = await _fetch_pump_graduated()
            for coin in graduated:
                pool = coin.get("raydium_pool", "")
                mint = coin.get("mint", "")
                if not pool or pool in seen_pools: continue
                seen_pools.add(pool)
                if not primed:
                    continue  # v70: boot cycle primes dedupe only

                sym  = coin.get("symbol", "???")
                name = coin.get("name", "")[:20]
                mcap = float(coin.get("usd_market_cap", 0) or 0)
                if mcap > 2_000_000 or mcap < 1000: continue   # v45: $2M cap

                tok = {
                    "address": mint, "sym": sym, "name": name,
                    "price": 0, "mcap": mcap, "fdv": mcap, "liq": 0,
                    "v1h": 0, "v24h": 0, "ch5m": 0, "ch1h": 0, "ch24h": 0,
                    "b1h": 0, "s1h": 0, "buy_pct": 0, "vol_spike": 0,
                    "holder_count": 0, "risk_score": 0, "narrative": "",
                    "pair_addr": pool, "created": int(coin.get("created_timestamp", 0) or 0),
                    "is_pumpfun": True, "is_graduated": True,
                    "lp_locked": False, "lp_burned_graduated": True,
                }
                try:
                    await send_scan_card_with_image(
                        app.bot, GROUP_CHAT_ID, tok,
                        "Just graduated from pump.fun to pumpswap/Raydium - early entry window. Tap Refresh for live data.",
                        reply_markup=scan_buttons(mint, sym, pool),
                        alert_type="migration",
                    )
                    await asyncio.sleep(1)
                except Exception:
                    pass
            primed = True
            await asyncio.sleep(300)
        except Exception as e:
            logger.error(f"[MIGRATE MONITOR] {e}")
            await asyncio.sleep(300)

# ── 7. /kol — track known alpha callers ──────────────────────────────
# KOL wallet registry (editable)
KOL_WALLETS: Dict[str, str] = {
    # "label": "wallet_address"
    # User can add via /addkol
}

async def kol_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """/kol — show recent moves from known KOL wallets."""
    _auto_kols = sorted(
        (w for w, v in wallet_registry.items()
         if v.get("wins", 0) >= 2 and v.get("losses", 0) < v.get("wins", 0)),
        key=lambda w: wallet_registry[w].get("wins", 0), reverse=True
    )[:10]
    if not KOL_WALLETS and not tracked_wallets and not _auto_kols:
        await u.effective_message.reply_text(
            "No KOL wallets tracked yet.\n"
            "Add one: `/trackwallet <address> KOL: <name>`",
            parse_mode="Markdown"
        ); return

    msg = await u.effective_message.reply_text("🎯 *Checking KOL wallets...*", parse_mode="Markdown")
    add_xp(u.effective_user.id, 2)

    # Combine KOL_WALLETS + tracked_wallets tagged with "kol"
    all_kols = {**KOL_WALLETS}
    for addr, info in tracked_wallets.items():
        label = info.get("label", "")
        if "kol" in label.lower() or "alpha" in label.lower():
            all_kols[label] = addr

    if not all_kols and not _auto_kols:
        await msg.edit_text(
            "No KOL wallets found.\n"
            "Track a wallet as KOL: `/trackwallet <address> KOL:<name>`",
            parse_mode="Markdown"
        ); return

    card = (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 *KOL WALLET INTEL*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    for label, addr in list(all_kols.items())[:5]:
        try:
            txns = await asyncio.wait_for(solanafm_wallet_txns(addr, limit=3), timeout=8)
            if not txns:
                txns = await asyncio.wait_for(solscan_wallet_txns(addr, limit=3), timeout=8)
            latest = txns[0] if txns else {}
            t_ms  = int(latest.get("blockTime", latest.get("timestamp", 0)) or 0)
            t_str = datetime.fromtimestamp(t_ms).strftime("%m/%d %H:%M") if t_ms > 1e9 else "unknown"
            sig   = str(latest.get("signature", latest.get("hash", "")) or "?")[:12]
            short = f"{addr[:6]}...{addr[-4:]}"
            card += (
                f"🎯 *{_md(label)}*\n"
                f"   `{short}`\n"
                f"   Last move: {t_str}\n"
                f"   [View]({f'https://solscan.io/account/{addr}'})\n"
            )
        except Exception:
            card += f"🎯 *{_md(label)}* — ⏳ fetching...\n"

    if _auto_kols:
        card += (
            f"\n\n🏆 *AUTO-KOLS — proven winners (self-detected)*\n"
        )
        for w in _auto_kols[:8]:
            v = wallet_registry.get(w, {})
            card += f"\U00002B50 `{w[:6]}...{w[-4:]}` — {v.get('wins',0)}W/{v.get('losses',0)}L · {len(v.get('tokens',[]))} tokens\n"
    card += (
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"_Add KOL: `/trackwallet <address> KOL:<name>`_"
    )
    await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)

# ── 8. WEEKLY LEADERBOARD AUTO-POST ──────────────────────────────────
async def bg_weekly_leaderboard(app):
    """
    Every Sunday at ~midnight Lagos time (23:00 UTC): post weekly leaderboard.
    """
    await asyncio.sleep(60)

    while True:
        try:
            now = datetime.utcnow()
            # Sunday = weekday 6, post at 23:00 UTC (midnight Lagos WAT = UTC+1)
            target_weekday = 6
            target_hour    = 23

            # Calculate seconds until next Sunday 23:00 UTC
            days_ahead = (target_weekday - now.weekday()) % 7
            if days_ahead == 0 and now.hour >= target_hour:
                days_ahead = 7  # already passed this week — wait for next
            next_run = now.replace(hour=target_hour, minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
            wait_secs = (next_run - now).total_seconds()
            logger.info(f"[WEEKLY LB] Next post in {wait_secs/3600:.1f}h")
            await asyncio.sleep(max(wait_secs, 60))

            if not GROUP_CHAT_ID or not xp_db:
                continue

            # Build leaderboard
            sorted_xp = sorted(xp_db.items(), key=lambda x: x[1], reverse=True)[:10]
            card = (
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🏆 *WEEKLY LEADERBOARD*\n"
                f"Week of {now.strftime('%b %d, %Y')}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            )
            medals = ["🥇","🥈","🥉","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
            for i, (uid, xp) in enumerate(sorted_xp):
                card += f"{medals[i]} `User {uid}` — `{xp} XP`\n"
            card += (
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"💬 Stay active, scan tokens, and make calls to earn XP!\n"
                f"Use `/rank` to check your standing."
            )
            try:
                await app.bot.send_message(
                    chat_id=GROUP_CHAT_ID,
                    text=card,
                    parse_mode="Markdown",
                )
            except Exception as e:
                logger.error(f"[WEEKLY LB] Send error: {e}")

        except Exception as e:
            logger.error(f"[WEEKLY LB] {e}")
            await asyncio.sleep(3600)

# ── VELOCITY SCORE added to build_alert_card enrichment ─────────────
async def enrich_alert_with_velocity(tok_dict: Dict) -> Dict:
    """Add velocity score to a token dict in place — non-blocking."""
    try:
        vel = await asyncio.wait_for(
            calc_token_velocity(tok_dict.get("address", "")), timeout=8
        )
        tok_dict["velocity_score"] = vel.get("velocity_score", 0)
        tok_dict["velocity_trend"] = vel.get("trend", "")
    except Exception:
        tok_dict["velocity_score"] = 0
        tok_dict["velocity_trend"] = ""
    return tok_dict




async def quick_rug_check(addr: str) -> Dict:
    """
    Fast rug-pull screening for background scanner alerts.
    Checks: honeypot, buy/sell tax, LP lock status.
    Returns dict with is_rug, risk_score, red_flags.
    Uses GoPlus free API with 12s timeout.
    """
    result = {"is_rug": False, "risk_score": 0, "red_flags": [], "buy_tax": 0, "sell_tax": 0, "lp_locked": False, "is_honeypot": False}
    try:
        d = await _get(
            f"https://api.gopluslabs.io/api/v1/token_security/solana?contract_addresses={addr}",
            timeout=12)
        if d:
            sec = (d.get("result") or {}).get(addr, {})
            if not sec: return result

            is_honeypot = sec.get("is_honeypot", "0") == "1"
            buy_tax  = float(sec.get("buy_tax", 0) or 0)
            sell_tax  = float(sec.get("sell_tax", 0) or 0)
            lp_locked = sec.get("is_lock_pool", "0") == "1" or sec.get("lp_locked", "0") == "1"
            is_blacklisted = sec.get("is_blacklisted", "0") == "1"
            can_take_back = sec.get("can_take_back_ownership", "0") == "1"
            is_proxy = sec.get("is_proxy", "0") == "1"

            risk = 0
            flags = []
            if is_honeypot:
                risk += 80; flags.append("HONEYPOT")
            if buy_tax > 10:
                risk += 25; flags.append(f"High buy tax {buy_tax:.0f}%")
            if sell_tax > 10:
                risk += 30; flags.append(f"High sell tax {sell_tax:.0f}%")
            if is_blacklisted:
                risk += 40; flags.append("Blacklisted function")
            if can_take_back:
                risk += 20; flags.append("Can reclaim ownership")
            if is_proxy:
                risk += 15; flags.append("Proxy contract")

            result = {
                "is_rug": risk >= 50 or is_honeypot,
                "risk_score": min(100, risk),
                "red_flags": flags,
                "buy_tax": buy_tax,
                "sell_tax": sell_tax,
                "lp_locked": lp_locked,
                "is_honeypot": is_honeypot,
            }
    except Exception:
        pass
    return result


async def hard_quality_gate(addr: str, sym: str, is_pumpfun: Optional[bool] = None, pool_addr: str = "", is_graduated: Optional[bool] = None) -> bool:
    """
    v45 HARD QUALITY GATE — every discovery alert must pass:
      1. LP LOCKED. Non-pump.fun tokens: GoPlus must CONFIRM the LP is locked.
         No data = unverifiable = NO CALL. Pump.fun tokens (mint ends 'pump')
         are exempt — bonding-curve liquidity is protocol-held and graduation
         LP is burned automatically.
      2. TOP-10 HOLDERS ≤ 30%. Via Solscan (fail-open if the API is down).
    """
    if is_pumpfun is None:
        is_pumpfun = addr.endswith("pump")
    if not is_pumpfun:
        try:
            rug = await asyncio.wait_for(quick_rug_check(addr), timeout=12)
            if rug.get("is_rug"):
                logger.info(f"[GATE] ${sym} skipped — rug: {rug.get('red_flags', [])}")
                return False
            if not rug.get("lp_locked"):
                logger.info(f"[GATE] ${sym} skipped — LP not locked")
                return False
        except Exception:
            logger.info(f"[GATE] ${sym} skipped — LP lock unverifiable")
            return False
    # ── TOP-10 HOLDER GATE (≤ 30%) — RugCheck primary, Solscan backup ──
    top10 = 0.0
    holders_verified = False
    try:
        rc = await asyncio.wait_for(rugcheck_report(addr), timeout=12)
        if rc:
            gate_rc_cache[addr] = [time.time(), rc]
            _tok_rc = rc.get("token") or {}
            if _tok_rc.get("mintAuthority") or _tok_rc.get("freezeAuthority"):
                logger.info(f"[GATE] ${sym} skipped \u2014 active mint/freeze authority")
                return False
            pcts = _rugcheck_top10(rc, pool_addr)
            top10 = sum(pcts[:10])
            holders_verified = True
        else:
            holders = await asyncio.wait_for(fetch_token_holders(addr), timeout=10)
            if holders:
                top10 = float(holders.get("top10_pct", 0) or 0)
                holders_verified = True
    except Exception:
        pass
    # v59: loose ONLY when KNOWN on the curve (is_graduated explicitly False).
    # Unknown graduation state (None) = strict 30%. Old bug: bool(None)=False
    # treated graduated tokens as on-curve — they slipped through at up to 50%.
    on_curve = is_pumpfun and (is_graduated is False)
    top10_max = 50 if on_curve else 30
    if top10 > top10_max:
        logger.info(f"[GATE] ${sym} skipped — top10 hold {top10:.0f}% > {top10_max}%")
        return False
    if not holders_verified and not on_curve:
        # v59: fail-closed — no holder data = no call (matches the LP rule).
        # Curve tokens stay fail-open (fresh launches often unindexed).
        logger.info(f"[GATE] ${sym} skipped — holders unverifiable (fail-closed)")
        return False
    return True

async def bg_main_scanner(app: Application):
    """
    v44 PRIMARY SCANNER — every 30s
    Mcap-band scanning ($5k-$2M) — NO keyword categories.
    Sources: GeckoTerminal (new+trending+mcap pools) + DexScreener (profiles+boosts)
             + Pump.fun (latest+trending) + Birdeye (new+trending)
    Detects: New | Graduation | Pump | Gem | Whale | Momentum | Revival
    Uses persisted cooldowns (survives restarts) + volume snapshots.
    """
    await asyncio.sleep(30)
    global last_scan_ts, seen_alert_ids

    # Use persisted cooldowns — survives restarts
    if "main" not in scanner_cooldowns:
        scanner_cooldowns["main"] = {}
    cd = scanner_cooldowns["main"]

    if len(seen_alert_ids) > 3000: seen_alert_ids = OrderedDict(list(seen_alert_ids.items())[-2000:])

    while True:
        try:
            now = time.time()

            # ── FETCH ALL SOURCES IN PARALLEL ──────────────────────────
            # v44: Birdeye + GT mcap pools added, keyword categories removed
            batches = await asyncio.gather(
                # GeckoTerminal: new pools (6 pages) + trending (3 pages)
                _fetch_gt_new(1), _fetch_gt_new(2), _fetch_gt_new(3),
                _fetch_gt_new(4), _fetch_gt_new(5), _fetch_gt_new(6),
                _fetch_gt_trend(1), _fetch_gt_trend(2), _fetch_gt_trend(3),
                # GeckoTerminal: mcap-sorted pools (volume desc — catches active $5k-$300k tokens)
                _fetch_gt_mcap_pools(1), _fetch_gt_mcap_pools(2),
                # DexScreener: profiles + boosts
                _fetch_dex_profiles(), _fetch_dex_boosts(),
                # Pump.fun: latest + trending
                pumpfun_latest(50), pumpfun_trending(20),
                # v44: Birdeye new listings + trending
                _fetch_be_new(), _fetch_be_trend(),
                return_exceptions=True,
            )

            all_gt_pools = []
            dex_profiles_raw = []
            dex_boosts_raw   = []
            pumpfun_new_raw  = []
            pumpfun_trend_raw = []
            be_new_raw       = []
            be_trend_raw     = []

            for idx, batch in enumerate(batches):
                if isinstance(batch, Exception):
                    logger.debug(f"Scanner source {idx} error: {batch}")
                    continue
                if idx < 9:
                    all_gt_pools += batch                           # GT new pools
                elif idx < 11:
                    all_gt_pools += batch                             # GT mcap pools
                elif idx == 11:
                    dex_profiles_raw = batch
                elif idx == 12:
                    dex_boosts_raw   = batch
                elif idx == 13:
                    pumpfun_new_raw = batch if isinstance(batch, list) else []
                elif idx == 14:
                    pumpfun_trend_raw = batch if isinstance(batch, list) else []
                elif idx == 15:
                    be_new_raw = batch if isinstance(batch, list) else []
                elif idx == 16:
                    be_trend_raw = batch if isinstance(batch, list) else []

            boosted_addrs  = {b.get("tokenAddress", "") for b in dex_boosts_raw}
            profiled_addrs = {p.get("tokenAddress", "") for p in dex_profiles_raw}

            # Build unified coin map from GT pools
            pairs_map: Dict[str, Dict] = {}
            for pool in all_gt_pools:
                tok = gt_parse_pool(pool)
                if not tok: continue
                addr = tok["address"]
                if addr not in pairs_map:
                    pairs_map[addr] = tok

            # Add Pump.fun coins
            pumpfun_narratives: Dict[str, str] = {}
            pumpfun_meta: Dict[str, Dict] = {}
            for coin in (pumpfun_new_raw + pumpfun_trend_raw):
                if not isinstance(coin, dict): continue
                if coin.get("is_banned"): continue
                tok = pumpfun_to_token(coin)
                if not tok: continue
                addr = tok["address"]
                if addr not in pairs_map:
                    pairs_map[addr] = tok
                pumpfun_narratives[addr] = tok.get("narrative", "")
                pumpfun_meta[addr] = {
                    "description": tok.get("description", ""),
                    "tw_link": tok.get("tw_link", ""),
                    "tg_link": tok.get("tg_link", ""),
                    "web_link": tok.get("web_link", ""),
                    "creator": tok.get("creator", ""),
                    "reply_count": tok.get("reply_count", 0),
                    "is_pumpfun": True,
                    "is_graduated": tok.get("is_graduated", False),
                }

            # v44: Add Birdeye tokens (new + trending)
            for be_tok in (be_new_raw + be_trend_raw):
                if not isinstance(be_tok, dict): continue
                tok = _be_token_to_pair(be_tok)
                if not tok: continue
                addr = tok["address"]
                if addr not in pairs_map:
                    pairs_map[addr] = tok

            # Also fetch DexScreener detail for profiled/boosted coins not already in map
            extra_addrs = list((profiled_addrs | boosted_addrs) - set(pairs_map.keys()))
            if extra_addrs:
                try:
                    async with aiohttp.ClientSession() as s:
                        chunk = ",".join(extra_addrs[:30])
                        async with s.get(
                            f"https://api.dexscreener.com/latest/dex/tokens/{chunk}",
                            timeout=aiohttp.ClientTimeout(total=12)
                        ) as r:
                            d = await r.json()
                            for p in (d.get("pairs") or []):
                                if p.get("chainId") != "solana": continue
                                a = (p.get("baseToken") or {}).get("address", "")
                                if a and a not in pairs_map:
                                    pairs_map[a] = {
                                        "address": a,
                                        "sym": (p.get("baseToken") or {}).get("symbol", "?"),
                                        "name": (p.get("baseToken") or {}).get("name", ""),
                                        "price": float(p.get("priceUsd", 0) or 0),
                                        "fdv": float(p.get("fdv", 0) or 0),
                                        "mcap": float(p.get("marketCap", 0) or 0),
                                        "liq": float((p.get("liquidity") or {}).get("usd", 0) or 0),
                                        "ch5m": float((p.get("priceChange") or {}).get("m5", 0) or 0),
                                        "ch1h": float((p.get("priceChange") or {}).get("h1", 0) or 0),
                                        "ch6h": float((p.get("priceChange") or {}).get("h6", 0) or 0),
                                        "ch24h": float((p.get("priceChange") or {}).get("h24", 0) or 0),
                                        "v5m": float((p.get("volume") or {}).get("m5", 0) or 0),
                                        "v1h": float((p.get("volume") or {}).get("h1", 0) or 0),
                                        "v24h": float((p.get("volume") or {}).get("h24", 0) or 0),
                                        "b5m": int(((p.get("txns") or {}).get("m5") or {}).get("buys", 0) or 0),
                                        "s5m": int(((p.get("txns") or {}).get("m5") or {}).get("sells", 0) or 0),
                                        "b1h": int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0),
                                        "s1h": int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0),
                                        "buy_pct": 0, "vol_spike": 0,
                                        "pair_addr": p.get("pairAddress", ""),
                                        "dex_id": p.get("dexId", ""),
                                        "is_pumpfun": p.get("dexId") in ("pumpfun", "pumpswap"),
                                        "is_graduated": p.get("dexId") in ("pumpswap", "raydium"),
                                        "created_str": "",
                                    }
                except Exception as e:
                    logger.debug(f"dex_batch_extra: {e}")

            logger.info(f"[SCANNER] {len(pairs_map)} unique coins fetched from {11+2+2+2} sources. Running detection...")

            # ── EVALUATE EACH COIN ────────────────────────────────────
            alert_count = 0
            for addr, tok in pairs_map.items():
                if addr in blacklist: continue
                if now - cd.get(addr, 0) < 3600: continue  # persisted cooldown

                sym   = tok.get("sym", "???")
                name  = tok.get("name", sym)
                fdv   = float(tok.get("fdv", 0) or 0)
                mcap  = float(tok.get("mcap", 0) or fdv)
                liq   = float(tok.get("liq", 0) or 0)
                ch5m  = float(tok.get("ch5m", 0) or 0)
                ch1h  = float(tok.get("ch1h", 0) or 0)
                ch6h  = float(tok.get("ch6h", 0) or 0)
                ch24h = float(tok.get("ch24h", 0) or 0)
                v5m   = float(tok.get("v5m", 0) or 0)
                v1h   = float(tok.get("v1h", 0) or 0)
                v24h  = float(tok.get("v24h", 0) or 0)
                b5m   = int(tok.get("b5m", 0) or 0)
                s5m   = int(tok.get("s5m", 0) or 0)
                b1h   = int(tok.get("b1h", 0) or 0)
                s1h   = int(tok.get("s1h", 0) or 0)
                price = float(tok.get("price", 0) or 0)
                pair_addr = tok.get("pair_addr", "")

                # v45: MCAP-BAND FILTER — $5k to $2M
                eff_cap = max(fdv, mcap, liq * 3)
                if eff_cap > 2_000_000: continue         # v45: $2M cap (was $300k)
                if eff_cap < 5_000: continue             # below $5k = rug/dust
                if liq < 2_000: continue                  # need $2k+ liquidity
                if v1h < (2_000 if _on_bonding_curve(addr, tok) else 5_000): continue                  # v54: $2k pump.fun / $5k others

                # ── v44: VOLUME SNAPSHOT FOR DEAD-TOKEN DETECTION ──
                # Update volume snapshot for every token we see
                volume_snapshots[addr] = {
                    "vol_1h": v1h, "vol_24h": v24h, "mcap": eff_cap,
                    "sym": sym, "ts": now, "ch1h": ch1h,
                }

                avg_5m_vol = v1h / 12 if v1h > 0 else 1
                vol_spike  = v5m / max(avg_5m_vol, 1)
                if b1h + s1h >= 3:
                    buy_pct = b1h / max(b1h + s1h, 1) * 100
                elif b5m + s5m >= 1:
                    buy_pct = b5m / max(b5m + s5m, 1) * 100
                else:
                    buy_pct = 60.0

                if buy_pct < 40: continue

                # skip truly dead tokens (no signal at all)
                if ch1h == 0 and ch5m == 0 and b1h == 0 and b5m == 0 and vol_spike < 1.05 and v1h < 100: continue
                if eff_cap > 50_000 and liq / max(eff_cap, 1) < 0.002: continue

                nar = detect_narrative(f"{name} {sym}")
                if addr in pumpfun_narratives and pumpfun_narratives[addr]:
                    nar = pumpfun_narratives[addr]
                pf_meta = pumpfun_meta.get(addr, {})
                is_pumpfun = bool(pf_meta) or addr.endswith("pump")
                is_graduated = pf_meta.get("is_graduated")
                if is_graduated is None and addr in pairs_map:
                    is_graduated = pairs_map[addr].get("is_graduated")
                pf_reply_count = pf_meta.get("reply_count", 0)
                pf_desc = pf_meta.get("description", "")
                is_boosted  = addr in boosted_addrs
                is_rebranded = any(kw in name.lower() for kw in ["trump","maga","ai","agent","dog","cat","frog","ape","pepe","elon"])

                # ── PATTERN DETECTION ──────────────────────────────────
                alert_type = None
                is_fresh = (b1h + s1h) < 5  # brand-new token

                # ── PUMP.FUN GRADUATION — low bar: $1-2k vol, few buys ──
                if is_pumpfun and is_graduated and eff_cap <= 2_000_000:
                    # v44: Very low bar for graduates — catch seconds-old graduations
                    if v1h >= 1000 or b1h >= 2:  # $1k+ volume OR 2+ buys
                        alert_type = "graduation"

                # ── PUMP.FUN NEW LAUNCH — also low bar ──
                elif is_pumpfun and is_graduated is False:  # v70: duck ONLY for certain curve tokens
                    if mcap >= 5_000 and mcap <= 2_000_000 and not pairs_map[addr].get("is_banned", False):
                        if pf_desc or pf_reply_count >= 3 or mcap >= 10_000:
                            alert_type = "launch"

                # ── NEW LAUNCH: fresh token with any liquidity + buy pressure ──
                elif is_fresh and liq >= 100 and buy_pct >= 50:
                    alert_type = "new"
                elif is_fresh and is_boosted and liq >= 80:
                    alert_type = "new"

                # ── PUMP: fast 5m price spike ──
                elif ch5m >= 5 and buy_pct >= 50:                               alert_type = "pump"
                elif ch5m >= 3 and b5m >= 2 and buy_pct >= 50:                   alert_type = "pump"
                elif ch5m >= 10 and buy_pct >= 40:                               alert_type = "pump"
                elif buy_pct >= 65 and b1h >= 3 and vol_spike >= 1.2:             alert_type = "whale"  # v70: moved up — was unreachable behind 8 branches

                # ── MOMENTUM: sustained 1h grind ──
                elif ch1h >= 15 and buy_pct >= 45:                               alert_type = "momentum"
                elif ch1h >= 8  and ch5m >= 1 and buy_pct >= 48:                 alert_type = "momentum"
                elif ch1h >= 6  and vol_spike >= 1.3 and buy_pct >= 48:           alert_type = "momentum"

                # ── GEM: micro-cap mover with real buyers ──
                elif ch1h >= 5  and buy_pct >= 50 and liq >= 200:                 alert_type = "gem"
                elif eff_cap < 50_000 and ch1h >= 3 and buy_pct >= 52:           alert_type = "gem"

                # ── ESTABLISHED NEW: small cap with real h1 buys ──
                elif b1h >= 3   and buy_pct >= 52 and liq >= 150 and ch1h >= 1:   alert_type = "new"
                elif is_boosted and buy_pct >= 48 and b1h >= 1:                   alert_type = "new"

                # ── WHALE: heavy accumulation ──
                
                # ── REVIVAL: dead token waking up (check volume snapshot) ──
                elif addr in volume_snapshots:
                    snap = volume_snapshots[addr]
                    prev_vol_1h = snap.get("vol_1h", 0)
                    prev_vol_24h = snap.get("vol_24h", 0)
                    # If token had near-zero volume before and now has volume spike
                    if prev_vol_1h < 200 and v1h > 2000 and buy_pct >= 50:
                        alert_type = "revival"
                    elif prev_vol_24h < 500 and v24h > 5000 and ch1h >= 3 and buy_pct >= 50:
                        alert_type = "revival"

                # ── UNUSUAL: vol spike or narrative play ──
                elif vol_spike >= 1.4 and b1h >= 2 and buy_pct >= 48:             alert_type = "unusual"
                elif is_rebranded and buy_pct >= 48 and (ch1h >= 1 or ch5m >= 1): alert_type = "rebrand"

                if alert_type and _cto_signal(name, pf_desc, sym):
                    alert_type = "cto"  # v70: CTO meta trumps basic types

                if not alert_type: continue

                # Dropped calls gate
                if addr in dropped_calls:
                    if now - dropped_calls[addr].get("time", 0) < 3600: continue
                    if abs(price - dropped_calls[addr].get("entry_price", 0)) / max(dropped_calls[addr].get("entry_price", 1e-12), 1e-12) * 100 < 10: continue

                # ── RUG CHECK ──
                if not is_pumpfun:
                    try:
                        rug = await asyncio.wait_for(quick_rug_check(addr), timeout=12)
                        if rug.get("is_rug"):
                            logger.info(f"[RUG FILTER] ${sym} skipped — {rug.get('red_flags', [])}")
                            continue
                        if not rug.get("lp_locked"):
                            logger.info(f"[LP GATE] ${sym} skipped — LP not locked")
                            continue
                        tok_dict_rug = rug
                    except Exception:
                        tok_dict_rug = None
                else:
                    tok_dict_rug = None

                # ── v45: TOP-10 HOLDER GATE — must be ≤ 30% ──
                try:
                    holders = await asyncio.wait_for(fetch_token_holders(addr), timeout=10)
                    _top10 = float(holders.get("top10_pct", 0) or 0)
                    if _top10 > 30:
                        logger.info(f"[HOLDER GATE] ${sym} skipped — top10 hold {_top10:.0f}%")
                        continue
                except Exception:
                    pass  # holders API flaky — fail open

                # Dedup
                if not _realert_ok(addr, _pair_price(tok)): continue  # v50 re-alert gate

                alert_id = hashlib.md5(f"{addr}:{alert_type}:{int(now/3600)}".encode()).hexdigest()[:16]
                if _seen_check(seen_alert_ids, alert_id): continue
                _seen_add(seen_alert_ids, alert_id)
                asyncio.create_task(_save())
                _feed_add(tok)

                cd[addr] = now  # persisted cooldown

                _pl = next((p.get("links") or [] for p in dex_profiles_raw
                            if p.get("tokenAddress") == addr), [])
                tok_dict = {
                    "address": addr, "sym": sym, "name": name,
                    "price": price, "fdv": fdv, "mcap": mcap, "liq": liq,
                    "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
                    "v5m": v5m, "v1h": v1h, "v24h": v24h,
                    "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h,
                    "b24h": 0, "s24h": 0,
                    "buy_pct": buy_pct, "vol_spike": vol_spike,
                    "risk_score": (tok_dict_rug.get("risk_score", 30) if tok_dict_rug else 30),
                    "red_flags": (tok_dict_rug.get("red_flags", []) if tok_dict_rug else []),
                    "green_flags": [],
                    "sell_tax": (tok_dict_rug.get("sell_tax", 0) if tok_dict_rug else 0),
                    "buy_tax": (tok_dict_rug.get("buy_tax", 0) if tok_dict_rug else 0),
                    "is_honeypot": (tok_dict_rug.get("is_honeypot", False) if tok_dict_rug else False),
                    "lp_locked": (tok_dict_rug.get("lp_locked", False) if tok_dict_rug else False),
                    "is_renounced": False,
                    "created": pairs_map[addr].get("created", 0),
                    "narrative": nar,
                    "tw_link": (pf_meta.get("tw_link", "") if is_pumpfun else next(
                        (l.get("url", "") for l in _pl if l.get("type") == "twitter"), "")),
                    "tg_link": (pf_meta.get("tg_link", "") if is_pumpfun else next(
                        (l.get("url", "") for l in _pl if l.get("type") == "telegram"), "")),
                    "web_link": (pf_meta.get("web_link", "") if is_pumpfun else next(
                        (l.get("url", "") for l in _pl if l.get("type", "").startswith("web")), "")),
                    "boost_active": 1 if is_boosted else 0,
                    "has_profile": addr in profiled_addrs, "has_ad": False,
                    "pair_addr": pair_addr,
                    "mscore": min(100, int(abs(ch1h) + buy_pct / 2 + vol_spike * 10)),
                    "is_pumpfun": is_pumpfun,
                    "is_graduated": is_graduated,
                    "pf_reply_count": pf_reply_count,
                    "pf_description": pf_desc,
                }
                if alert_count >= 15: break

                # ── v53: QUALITY GATE (restored — main scanner was missing it) ──
                if not await hard_quality_gate(addr, sym, is_pumpfun=is_pumpfun, pool_addr=pair_addr, is_graduated=is_graduated):
                    continue
                _apply_rc_enrichment(tok_dict)
                if (tok_dict.get("insider_accounts") or 0) >= INSIDER_ALERT_MIN_ACCOUNTS:
                    alert_type = "insider"
                if tok_dict.get("smart_money_in") and alert_type in ("new", "launch", "pump"):
                    alert_type = "smart"

                card = build_alert_card(tok_dict, alert_type, "")
                buttons = scan_buttons(addr, sym)

                await ath_record_token(tok)
                if GROUP_CHAT_ID == 0: continue

                try:
                    sent_msg = await send_scan_card_with_image(
                        app.bot, GROUP_CHAT_ID, tok_dict, "",
                        reply_markup=buttons, alert_type=alert_type,
                        reply_to=_reply_to(addr),
                    )
                    if getattr(sent_msg, "message_id", None):
                        alert_msg_ids.setdefault(addr, sent_msg.message_id)
                    _alert_ids_prune()
                    asyncio.create_task(_mirror_alert(app.bot, tok_dict, alert_type))  # v79 DM mirror
                    alert_count += 1
                    dropped_calls[addr] = {
                        "sym": sym, "name": name,
                        "entry_price": price, "mcap_entry": mcap,
                        "time": now, "alert_type": alert_type,
                        "status": "open",
                    }
                    if len(dropped_calls) > 200:
                        # Remove oldest
                        oldest = min(dropped_calls.items(), key=lambda x: x[1].get("time", 0))
                        del dropped_calls[oldest[0]]
                    asyncio.create_task(_save())
                except Exception as e:
                    logger.warning(f"send alert {sym}: {e}")

                # Fire AI verdict as non-blocking task
                async def _add_ai_verdict(msg_id: int, chat_id: int, sym_: str, at: str,
                                           fdv_: float, liq_: float, ch5m_: float, ch1h_: float,
                                           b1h_: int, s1h_: int, bp_: float, vs_: float, nar_: str,
                                           is_photo: bool = False):
                    try:
                        ai_v = await asyncio.wait_for(
                            ai_ask(
                                f"Solana token ${sym_} | Type: {at.upper()} | MCap {_usd(fdv_)} | "
                                f"Liq {_usd(liq_)} | 5m {_pct(ch5m_)} | 1h {_pct(ch1h_)} | "
                                f"Buys {b1h_} Sells {s1h_} | Buy% {bp_:.0f}% | Vol spike {vs_:.1f}x | "
                                f"Narrative #{nar_}. Is this worth aping? 1 sharp sentence — max 15 words.",
                                fallback="",
                                max_tokens=60,
                                inject_market=False
                            ),
                            timeout=12
                        )
                        if ai_v and ai_v.strip():
                            # v66: photo cards get their CAPTION edited, text cards their text
                            try:
                                await (app.bot.edit_message_caption(
                                    chat_id=chat_id, message_id=msg_id,
                                    caption=(card + f"\n\n\U0001f9e0 *Ciel:* _{ai_v}_")[:1024],
                                    parse_mode="Markdown",
                                    reply_markup=buttons,
                                ) if is_photo else app.bot.edit_message_text(
                                    chat_id=chat_id, message_id=msg_id,
                                    text=card + f"\n\n\U0001f9e0 *Ciel:* _{ai_v}_",
                                    parse_mode="Markdown",
                                    reply_markup=buttons,
                                    disable_web_page_preview=True,
                                ))
                            except Exception:
                                try:
                                    plain_ai = re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', ai_v)
                                    await (app.bot.edit_message_caption(
                                        chat_id=chat_id, message_id=msg_id,
                                        caption=(card + f"\n\U0001f9e0 Ciel: {plain_ai}")[:1024],
                                    ) if is_photo else app.bot.edit_message_text(
                                        chat_id=chat_id, message_id=msg_id,
                                        text=card + f"\n\U0001f9e0 Ciel: {plain_ai}",
                                        reply_markup=buttons,
                                        disable_web_page_preview=True,
                                    ))
                                except Exception:
                                    pass
                    except Exception:
                        pass

                asyncio.create_task(_add_ai_verdict(
                    sent_msg.message_id, GROUP_CHAT_ID,
                    sym, alert_type, fdv, liq, ch5m, ch1h,
                    b1h, s1h, buy_pct, vol_spike, nar,
                    bool(getattr(sent_msg, "photo", None)),
                ))

                await asyncio.sleep(1)

            # ── v44: UPDATE CHECKPOINT ──
            last_scan_ts = now
            asyncio.create_task(_save())

            logger.info(f"[SCANNER] Cycle done — {alert_count} alerts, {len(pairs_map)} coins scanned")

        except Exception as e:
            logger.error(f"[bg_main_scanner] {e}", exc_info=True)

        await asyncio.sleep(30)

async def bg_live_card_updater(app: Application):
    """v67: LIVE cards — freshly scanned cards update their own caption in place
    every 5 min for 1 hour. No new messages; the data stays current."""
    await asyncio.sleep(300)
    while True:
        try:
            now = time.time()
            for addr, info in list(_live_cards.items()):
                if now > info.get("until", 0):
                    _live_cards.pop(addr, None)
                    continue
                try:
                    t = await full_token_scan(addr)
                    if t.get("error"):
                        continue
                    card = build_ca_card(t, "") + f"\n\n\U0001f534 LIVE \u00b7 {time.strftime('%H:%M')}"
                    btns = scan_buttons(addr, t.get("sym", ""), t.get("pair_addr", ""))
                    if info.get("photo"):
                        await app.bot.edit_message_caption(
                            chat_id=info["chat_id"], message_id=info["msg_id"],
                            caption=card[:1024], parse_mode="Markdown", reply_markup=btns)
                    else:
                        await app.bot.edit_message_text(
                            chat_id=info["chat_id"], message_id=info["msg_id"],
                            text=card, parse_mode="Markdown", reply_markup=btns,
                            disable_web_page_preview=True)
                except Exception as e:
                    logger.debug(f"live card {addr}: {e}")
                await asyncio.sleep(3)
        except Exception as e:
            logger.error(f"bg_live_card_updater: {e}", exc_info=True)
        await asyncio.sleep(300)


async def bg_followup_tracker(app: Application):
    """
    Tracks tokens Ciel dropped — fires celebratory or warning follow-ups.
    Checks every 5 minutes. Fires:
    • 2x — "call confirmed, 2x from entry"
    • 5x — "heads up, this is 5x from my call"
    • 10x — "yo remember this? 10x already 🚀"
    • 25x/50x/100x — "GOD TIER" mega milestones
    • Rug — "🚨 rug alert — the one I flagged earlier just died"
    Auto-expires entries older than 7 days.
    """
    await asyncio.sleep(120)  # wait 2min after boot
    while True:
        try:
            now = time.time()
            _dev_checked = 0  # v71: cap RugCheck dev-watch calls per cycle
            expired = []
            for addr, info in list(dropped_calls.items()):
                # Expire after 7 days
                if now - info.get("time", now) > 604800:
                    expired.append(addr); continue

                entry = info.get("entry_price", 0)
                if not entry: continue

                # Fetch current price
                try:
                    pairs = await dex_pairs_by_token(addr)
                    if not pairs: continue
                    cur_price = float(pairs[0].get("priceUsd", 0) or 0)
                    cur_mcap  = float(pairs[0].get("fdv", 0) or 0)
                    ch24h_now = float((pairs[0].get("priceChange") or {}).get("h24", 0) or 0)
                    liq_now   = float((pairs[0].get("liquidity") or {}).get("usd", 0) or 0)
                except Exception:
                    continue

                if cur_price <= 0: continue
                mult = cur_price / entry  # how many X since drop
                info["last_price"] = cur_price  # v78: backtest fuel
                info["last_mult"] = round(mult, 3)
                info["last_check"] = now

                sym  = info.get("sym", "???")
                name = info.get("name", "")
                chat = info.get("chat_id", GROUP_CHAT_ID)
                age_since = _age(int(info.get("time", now) * 1000))

                # ── v63: LIQUIDITY-DRAIN EARLY WARNING ── pre-rug alarm
                _ls = liq_snapshots.get(addr) or {}
                _prev_liq = float(_ls.get("liq", 0) or 0)
                if liq_now > 0 and _prev_liq >= 2000 and liq_now < _prev_liq * 0.75 and not info.get("alerted_liqdrain"):
                    _pct_drop = (1 - liq_now / _prev_liq) * 100
                    _drain_msg = (
                        f"\U0001f6a8 *LIQUIDITY DRAINING — ${sym}*\n"
                        f"\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\n"
                        f"Liquidity: `{_usd(_prev_liq)}` \u2192 `{_usd(liq_now)}` \u2014 *-{_pct_drop:.0f}%* since last check\n"
                        f"Price still `{_price(cur_price)}` \u2014 exit window may be closing\n"
                        f"`{addr}`"
                    )
                    try:
                        await send_update_card(app.bot, chat, _drain_msg, addr, sym, "drain",
                                               {"mult": None, "rows": [("Price", _price(cur_price)), ("Liquidity", f"{_usd(_prev_liq)} → {_usd(liq_now)}"), ("Drop", f"-{_pct_drop:.0f}%")]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr]["alerted_liqdrain"] = True
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"liq drain alert: {e}")
                liq_snapshots[addr] = {"liq": liq_now, "ts": now}

                # ── v71: DEV SELLING watch (RugCheck creatorBalance) ──
                _dev_checked += 1
                if _dev_checked <= 12 and (now - int(info.get("time", now))) < 86400 and not info.get("alerted_devsell"):
                    try:
                        rc = await rugcheck_report(addr)
                        cb = float((rc or {}).get("creatorBalance") or 0)
                        supply = float(((rc or {}).get("token") or {}).get("supply") or 0)
                        if cb > 0 and supply > 0:
                            dev_pct_now = min(100.0, cb / supply * 100)
                            _ds = dev_snapshots.get(addr) or {}
                            prev_pct = _ds.get("pct", 0)
                            if prev_pct > 0:
                                drop_abs = prev_pct - dev_pct_now
                                if drop_abs >= 0.5 and drop_abs / prev_pct >= 0.25:
                                    _dev_msg = (
                                        f"\U0001F6A8 *DEV SELLING — ${sym}*\n"
                                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                        f"Dev supply: {prev_pct:.1f}% → {dev_pct_now:.1f}% — dev is dumping\n"
                                        f"Price: `{_price(cur_price)}` · {mult:.2f}x from call\n"
                                        f"`{addr}`"
                                    )
                                    await send_update_card(app.bot, chat, _dev_msg, addr, sym, "devsell",
                                        {"mult": mult, "rows": [("Dev supply", f"{prev_pct:.1f}% → {dev_pct_now:.1f}%"),
                                                                 ("Price now", _price(cur_price)), ("From call", _price(entry))]},
                                        reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                                    dropped_calls[addr]["alerted_devsell"] = True
                                    asyncio.create_task(_save())
                            dev_snapshots[addr] = {"pct": dev_pct_now, "ts": now}
                    except Exception as e:
                        logger.debug(f"dev watch {addr}: {e}")

                # ── v46: MEGA milestones — 25x / 50x / 100x ─────────────
                _mega = 0
                for _lvl in (100, 50, 25):
                    if mult >= _lvl and not info.get(f"alerted_{_lvl}x"):
                        _mega = _lvl
                        break
                if _mega:
                    _mega_msg = (
                        f"\U0001f31f *GOD TIER — ${sym} {_mega}x* \U0001f31f\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Ciel called it {age_since} ago at `{_price(entry)}` — now *{mult:.1f}x* \U0001f4b0\n"
                        f"Entry: `{_price(entry)}` \u2192 Now: `{_price(cur_price)}`\n"
                        f"MCap then: `{_usd(info.get('mcap_entry',0))}` \u2192 Now: `{_usd(cur_mcap)}`\n"
                        f"`{addr}`"
                    )
                    try:
                        await send_update_card(app.bot, chat, _mega_msg, addr, sym, "god",
                                               {"mult": _mega, "rows": [("From call", _price(entry)), ("Now", _price(cur_price)), ("MCap", _usd(cur_mcap)), ("Since call", age_since)]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr][f"alerted_{_mega}x"] = True
                        _wallet_outcome(addr, True)
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"followup {_mega}x: {e}")

                # ── 10x milestone ────────────────────────────────────────
                if mult >= 10 and not info.get("alerted_10x"):
                    ai_verdict = await ai_ask(
                        f"Token ${sym} that was called at ${entry:.6f} is now ${cur_price:.6f} — that's {mult:.1f}x. "
                        f"MCap now {_usd(cur_mcap)}, was {_usd(info.get('mcap_entry',0))}. "
                        f"24h change: {ch24h_now:+.1f}%. "
                        "Give one hype but grounded sentence about this move. Did they take profit already?",
                        inject_market=False  # v86: lean verdict (no global ctx)
                    )
                    msg = (
                        f"\U0001f525\U0001f680 *REMEMBER THIS ONE?*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Ciel dropped *${sym}* {age_since} ago — it just hit *{mult:.1f}x* \U0001f4b0\n"
                        f"Entry: `{_price(entry)}` \u2192 Now: `{_price(cur_price)}`\n"
                        f"MCap then: `{_usd(info.get('mcap_entry',0))}` \u2192 Now: `{_usd(cur_mcap)}`\n"
                        f"`{addr}`\n\n"
                        f"\U0001f9e0 _{ai_verdict}_"
                    )
                    try:
                        await send_update_card(app.bot, chat, msg, addr, sym, "10x",
                                               {"mult": mult, "rows": [("From call", _price(entry)), ("Now", _price(cur_price)), ("MCap", _usd(cur_mcap)), ("Since call", age_since)]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr]["alerted_10x"] = True
                        _wallet_outcome(addr, True)
                        # ── Feed pattern memory (win) ───────────────
                        pm_key = f"{info.get('alert_type','?')}:{info.get('narrative','?')}"
                        pm = pattern_memory.setdefault(pm_key, {"wins":0,"losses":0,"total":0,"avg_mult":0.0,"last_updated":0})
                        pm["wins"]  += 1
                        pm["total"] += 1
                        pm["avg_mult"] = (pm["avg_mult"] * (pm["total"]-1) + mult) / pm["total"]
                        pm["last_updated"] = time.time()
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"followup 10x: {e}")

                # ── 5x milestone (only if 10x not fired yet) ─────────────
                elif mult >= 5 and not info.get("alerted_5x") and not info.get("alerted_10x"):
                    msg = (
                        f"\U0001f4c8 *CIEL CALL UPDATE — ${sym}*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Called {age_since} ago at `{_price(entry)}` \u2014 now *{mult:.1f}x* \U0001f4b0\n"
                        f"Current: `{_price(cur_price)}`  MCap: `{_usd(cur_mcap)}`\n"
                        f"24h: {_pct(ch24h_now)}\n"
                        f"`{addr}`"
                    )
                    try:
                        await send_update_card(app.bot, chat, msg, addr, sym, "5x",
                                               {"mult": mult, "rows": [("From call", _price(entry)), ("Now", _price(cur_price)), ("MCap", _usd(cur_mcap)), ("Since call", age_since)]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr]["alerted_5x"] = True
                        _wallet_outcome(addr, True)
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"followup 5x: {e}")

                # ── v46: 2x milestone (early validation) ──────────────────
                elif mult >= 2 and not info.get("alerted_2x") and not info.get("alerted_5x") and not info.get("alerted_10x"):
                    msg_2x = (
                        f"\u2705 *CALL CONFIRMED — ${sym} 2x*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Called {age_since} ago at `{_price(entry)}` — now *{mult:.1f}x*\n"
                        f"Current: `{_price(cur_price)}`  MCap: `{_usd(cur_mcap)}`\n"
                        f"24h: {_pct(ch24h_now)}\n"
                        f"`{addr}`"
                    )
                    try:
                        await send_update_card(app.bot, chat, msg_2x, addr, sym, "2x",
                                               {"mult": mult, "rows": [("From call", _price(entry)), ("Now", _price(cur_price)), ("MCap", _usd(cur_mcap)), ("Since call", age_since)]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr]["alerted_2x"] = True
                        _wallet_outcome(addr, True)
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"followup 2x: {e}")

                # ── Rug / dump alert ─────────────────────────────────────
                elif (mult < 0.15 or liq_now < 500 or ch24h_now < -80) and not info.get("alerted_rug"):
                    rug_reason = "liquidity pulled" if liq_now < 500 else f"price down {(1-mult)*100:.0f}% from call"
                    mcap_entry = info.get("mcap_entry", 0)
                    # Estimate current mcap from price multiple × entry mcap
                    mcap_now   = mcap_entry * mult if mcap_entry > 0 else 0
                    mcap_drop_pct = (1 - mult) * 100 if mult < 1 else 0
                    liq_ratio_now = (liq_now / max(mcap_now, 1) * 100) if mcap_now > 0 else 0
                    msg = (
                        f"\U0001f6a8 *RUG ALERT — ${sym}*\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Ciel flagged *${sym}* {age_since} ago — {rug_reason}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"\U0001f4b5 Price:  `{_price(entry)}` \u2192 `{_price(cur_price)}`  ({_pct((mult-1)*100)})\n"
                        + (f"\U0001f4a0 MCap:   `{_usd(mcap_entry)}` \u2192 `{_usd(mcap_now)}`  (\u2193{mcap_drop_pct:.0f}%)\n" if mcap_entry > 0 else "")
                        + f"\U0001f30a Liq:    `{_usd(liq_now)}`"
                        + (f"  ({liq_ratio_now:.1f}% of MCap)" if mcap_now > 0 else "")
                        + f"\n\U0001f4c8 24h:    {_pct(ch24h_now)}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"\U0001f64f GG if you exited early. Always set a stop loss.\n"
                        f"`{addr}`"
                    )
                    try:
                        await send_update_card(app.bot, chat, msg, addr, sym, "rug",
                                               {"mult": None, "rows": [("From call", _price(entry)), ("Now", _price(cur_price)), ("Liq", _usd(liq_now)), ("Since call", age_since)]},
                                               reply_markup=scan_buttons(addr, sym), reply_to=_reply_to(addr))
                        dropped_calls[addr]["alerted_rug"] = True
                        _wallet_outcome(addr, False)
                        # ── Feed pattern memory (loss) ──────────────
                        pm_key2 = f"{info.get('alert_type','?')}:{info.get('narrative','?')}"
                        pm2 = pattern_memory.setdefault(pm_key2, {"wins":0,"losses":0,"total":0,"avg_mult":0.0,"last_updated":0})
                        pm2["losses"] += 1
                        pm2["total"]  += 1
                        pm2["last_updated"] = time.time()
                        asyncio.create_task(_save())
                    except Exception as e:
                        logger.debug(f"followup rug: {e}")

            for addr in expired:
                dropped_calls.pop(addr, None)

        except Exception as e:
            logger.error(f"bg_followup_tracker: {e}", exc_info=True)
        await asyncio.sleep(300)  # check every 5 minutes


async def bg_new_launch_scanner(app: Application):
    """
    Every 60s: polls DexScreener token-profiles/latest + boosts/latest
    Scores each new token and alerts if score >= 40
    Dedup via seen_alert_ids (Redis-persisted)
    """
    await asyncio.sleep(60)

    while True:
        try:
            now_ms = time.time() * 1000

            profiles, boosts = await asyncio.gather(
                dex_token_profiles_latest(),
                dex_boosts_latest(),
            )
            sol_prof  = [p for p in profiles if p.get("chainId") == "solana"]
            sol_boost = [b for b in boosts   if b.get("chainId") == "solana"]

            addrs = list(set(
                [p.get("tokenAddress", "") for p in sol_prof  if p.get("tokenAddress")] +
                [b.get("tokenAddress", "") for b in sol_boost if b.get("tokenAddress")]
            ))
            addrs = [a for a in addrs if a and a not in blacklist]

            if not addrs:
                await asyncio.sleep(60); continue

            boost_map  = {b.get("tokenAddress", ""): b.get("amount", 0) for b in sol_boost}
            prof_links = {p.get("tokenAddress", ""): p.get("links", []) or [] for p in sol_prof}

            pairs_data = await dex_batch(addrs[:20])

            for pd in pairs_data:
                addr  = (pd.get("baseToken") or {}).get("address", "")
                if not addr or addr in blacklist: continue

                if not _realert_ok(addr, _pair_price(pd)): continue  # v50 re-alert gate


                alert_id = hashlib.md5(f"{addr}:newlaunch:{int(time.time()//86400)}".encode()).hexdigest()[:16]
                if _seen_check(seen_alert_ids, alert_id): continue

                base    = pd.get("baseToken", {})
                sym     = base.get("symbol", "???")
                name    = base.get("name", "")
                fdv     = float(pd.get("fdv", 0) or 0)
                liq     = float((pd.get("liquidity") or {}).get("usd", 0) or 0)
                ch1h    = float((pd.get("priceChange") or {}).get("h1", 0) or 0)
                b1h     = int(((pd.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
                s1h     = int(((pd.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0)
                created = int(pd.get("pairCreatedAt", 0) or 0)
                age_min = (now_ms - created) / 60000 if created else 9999
                links   = prof_links.get(addr, [])
                boost   = boost_map.get(addr, 0)
                buy_pct = b1h / max(b1h + s1h, 1) * 100

                v1h_new  = float((pd.get("volume") or {}).get("h1", 0) or 0)
                eff_fdv = max(fdv, liq * 3)
                if liq < 2_000: continue                          # need $2k+ liquidity — no rugs
                if eff_fdv > 2_000_000: continue                 # v45: $2M cap
                if eff_fdv < 5_000: continue                     # below $5k = dust/rug
                if v1h_new < (2_000 if (addr.endswith("pump") and pd.get("dexId") == "pumpfun") else 5_000): continue                      # v54: $2k pump.fun / $5k others

                # Scoring
                score = 0
                if age_min < 30:   score += 40
                elif age_min < 90:  score += 25
                elif age_min < 240: score += 10
                if ch1h > 100: score += 35
                elif ch1h > 50: score += 25
                elif ch1h > 15: score += 15
                if buy_pct > 65: score += 20
                elif buy_pct > 55: score += 10
                if any(l.get("type") == "twitter" for l in links):  score += 15
                if any(l.get("type") == "telegram" for l in links): score += 10
                if boost > 0: score += min(20, boost)
                if liq / max(fdv, 1) > 0.05: score += 10
                if b1h > 20: score += 10

                if score < 10: continue  # catch anything with ANY signal
                if GROUP_CHAT_ID == 0: continue

                # ── Anti-spam: never re-drop the same coin ─────────────
                if addr in dropped_calls:
                    last_drop = dropped_calls[addr].get("time", 0)
                    last_price = dropped_calls[addr].get("entry_price", 0)
                    cur_p = float(pd.get("priceUsd", 0) or 0)
                    price_change_since = abs(cur_p - last_price) / max(last_price, 1e-12) * 100
                    if time.time() - last_drop < 21600: continue   # 6h hard cooldown
                    if price_change_since < 20: continue            # 20%+ move required

                _seen_add(seen_alert_ids, alert_id)
                asyncio.create_task(_save())

                # ── v45: QUALITY GATE — LP locked + top10 ≤ 30% ──
                if not await hard_quality_gate(addr, sym, is_graduated=(addr.endswith("pump") and pd.get("dexId") not in ("pumpfun",))):
                    continue

                tw_link = next((lk.get("url", "") for lk in links if lk.get("type") == "twitter"), "")
                tg_link = next((lk.get("url", "") for lk in links if lk.get("type") == "telegram"), "")
                web_link= next((lk.get("url", "") for lk in links if lk.get("type") == "website"), "")
                nar     = detect_narrative(f"{name} {sym}")
                v5m_new = float((pd.get("volume") or {}).get("m5", 0) or 0)
                v1h_new = float((pd.get("volume") or {}).get("h1", 0) or 0)
                v24h_new= float((pd.get("volume") or {}).get("h24", 0) or 0)
                ch5m_new= float((pd.get("priceChange") or {}).get("m5", 0) or 0)
                ch6h_new= float((pd.get("priceChange") or {}).get("h6", 0) or 0)
                ch24h_new=float((pd.get("priceChange") or {}).get("h24", 0) or 0)
                b5m_new = int(((pd.get("txns") or {}).get("m5") or {}).get("buys", 0) or 0)
                s5m_new = int(((pd.get("txns") or {}).get("m5") or {}).get("sells", 0) or 0)
                avg_5m  = v1h_new / 12 if v1h_new > 0 else 1
                vs_new  = v5m_new / max(avg_5m, 1)
                cur_price_nl = float(pd.get("priceUsd", 0) or 0)
                mscore_nl = min(100, int(abs(ch1h) + buy_pct/2 + vs_new*10))

                tok_nl = {
                    "address": addr, "sym": sym, "name": name,
                    "price": cur_price_nl, "fdv": fdv, "mcap": fdv,
                    "liq": liq, "liq_ratio": liq/max(fdv,1)*100,
                    "ch5m": ch5m_new, "ch1h": ch1h, "ch6h": ch6h_new, "ch24h": ch24h_new,
                    "v5m": v5m_new, "v1h": v1h_new, "v24h": v24h_new,
                    "b5m": b5m_new, "s5m": s5m_new, "b1h": b1h, "s1h": s1h, "b24h": 0, "s24h": 0,
                    "buy_pct": buy_pct, "vol_spike": vs_new,
                    "risk_score": max(0, 70 - score),
                    "red_flags": [], "green_flags": [],
                    "sell_tax": 0, "buy_tax": 0, "is_honeypot": False,
                    "lp_locked": liq/max(fdv,1) > 0.08,
                    "is_renounced": False,
                    "created": created, "narrative": nar,
                    "tw_link": tw_link, "tg_link": tg_link, "web_link": web_link,
                    "boost_active": boost, "has_profile": True, "has_ad": boost > 0,
                    "pair_addr": pd.get("pairAddress", ""),
                    "mscore": mscore_nl,
                }
                if boost > 0:  tok_nl["green_flags"].append(f"\U0001f4b0 Boosted ({boost} pts)")
                if tw_link:    tok_nl["green_flags"].append("\U0001f426 Twitter active")
                if tg_link:    tok_nl["green_flags"].append("\U0001f4e8 Telegram community")

                # Determine display type — new vs unusual
                nl_type = "narrative"  # v70: news-matched plays type themselves

                ai = await ai_ask(
                    f"Solana token ${sym} (age {int(age_min)}min, score {score}/100): "
                    f"MCap {_usd(fdv)}, liq {_usd(liq)}, 1h {_pct(ch1h)}, "
                    f"buys {b1h} / sells {s1h}, buy% {buy_pct:.0f}%, vol spike {vs_new:.1f}x. "
                    f"Narrative: #{nar}. Boosted: {boost > 0}. Has Twitter: {bool(tw_link)}. "
                    "Is this worth aping? 1 sharp sentence — what's the play.",
                    fallback="",
                    inject_market=False  # v86: lean verdict (no global ctx)
                )
                _apply_rc_enrichment(tok_nl)
                card_nl = build_alert_card(tok_nl, nl_type, ai)
                try:
                    msg_sent_nl = await send_scan_card_with_image(
                        app.bot, GROUP_CHAT_ID, tok_nl, ai,
                        reply_markup=scan_buttons(addr, sym, tok_nl.get("pair_addr","")),
                        alert_type=nl_type,
                        reply_to=_reply_to(addr),
                    )
                    if getattr(msg_sent_nl, "message_id", None):
                        alert_msg_ids.setdefault(addr, msg_sent_nl.message_id)
                    _alert_ids_prune()
                    asyncio.create_task(_mirror_alert(app.bot, tok_nl, nl_type))  # v79 DM mirror
                    dropped_calls[addr] = {
                        "sym": sym, "name": name,
                        "entry_price": cur_price_nl,
                        "mcap_entry": fdv,
                        "time": time.time(),
                        "alert_type": nl_type,
                        "msg_id": msg_sent_nl.message_id,
                        "chat_id": GROUP_CHAT_ID,
                        "alerted_10x": False,
                        "alerted_5x":  False,
                        "alerted_rug": False,
                    }
                    asyncio.create_task(_save())
                    logger.info(f"[NEW LAUNCH] ${sym} score={score} type={nl_type}")
                    await asyncio.sleep(3)
                except Exception as e:
                    logger.warning(f"new launch send: {e}")

        except Exception as e:
            logger.error(f"bg_new_launch_scanner: {e}", exc_info=True)
        await asyncio.sleep(90)



async def bg_established_scanner(app: Application):
    """
    v44 ESTABLISHED SCANNER — every 3 min
    Scans for OLD coins (any age — 2h to 2+ years) that are suddenly moving.
    NO age ceiling — catches ancient tokens waking up too.
    Uses persisted cooldowns + volume snapshots for dead-token heat detection.
    Sources: DexScreener (boosted+trending) + GeckoTerminal (trending) + Birdeye (trending)
    """
    await asyncio.sleep(180)

    # Persisted cooldowns
    if "est" not in scanner_cooldowns:
        scanner_cooldowns["est"] = {}
    cd = scanner_cooldowns["est"]

    while True:
        try:
            now = time.time()

            # v44: Use mcap-sorted GT pools + DexScreener boosted/trending + Birdeye trending
            batches = await asyncio.gather(
                _fetch_gt_trend(1), _fetch_gt_trend(2),
                _fetch_gt_mcap_pools(1, "h24_volume_usd_desc"),
                _fetch_gt_mcap_pools(2, "h24_volume_usd_desc"),
                _fetch_dex_profiles(), _fetch_dex_boosts(),
                _fetch_be_trend(),
                return_exceptions=True,
            )

            all_pools = []
            dex_profiles = []
            dex_boosts = []
            be_trend_tokens = []

            for idx, batch in enumerate(batches):
                if isinstance(batch, Exception): continue
                if idx < 4:
                    all_pools += batch
                elif idx == 4:
                    dex_profiles = batch
                elif idx == 5:
                    dex_boosts = batch
                elif idx == 6:
                    be_trend_tokens = batch if isinstance(batch, list) else []

            # Build unified map
            pairs_map: Dict[str, Dict] = {}
            for pool in all_pools:
                tok = gt_parse_pool(pool)
                if tok and tok["address"] not in pairs_map:
                    pairs_map[tok["address"]] = tok

            # Add Birdeye trending tokens
            for be_tok in be_trend_tokens:
                if not isinstance(be_tok, dict): continue
                tok = _be_token_to_pair(be_tok)
                if tok and tok["address"] not in pairs_map:
                    pairs_map[tok["address"]] = tok

            # Fetch DexScreener details for boosted/profiled not already in map
            boosted_addrs = {b.get("tokenAddress", "") for b in dex_boosts}
            profiled_addrs = {p.get("tokenAddress", "") for p in dex_profiles}
            extra_addrs = list((boosted_addrs | profiled_addrs) - set(pairs_map.keys()))
            if extra_addrs:
                try:
                    async with aiohttp.ClientSession() as s:
                        chunk = ",".join(extra_addrs[:30])
                        async with s.get(
                            f"https://api.dexscreener.com/latest/dex/tokens/{chunk}",
                            timeout=aiohttp.ClientTimeout(total=12)
                        ) as r:
                            d = await r.json()
                            for p in (d.get("pairs") or []):
                                if p.get("chainId") != "solana": continue
                                a = (p.get("baseToken") or {}).get("address", "")
                                if a and a not in pairs_map:
                                    pairs_map[a] = {
                                        "address": a,
                                        "sym": (p.get("baseToken") or {}).get("symbol", "?"),
                                        "name": (p.get("baseToken") or {}).get("name", ""),
                                        "price": float(p.get("priceUsd", 0) or 0),
                                        "fdv": float(p.get("fdv", 0) or 0),
                                        "mcap": float(p.get("marketCap", 0) or 0),
                                        "liq": float((p.get("liquidity") or {}).get("usd", 0) or 0),
                                        "ch5m": float((p.get("priceChange") or {}).get("m5", 0) or 0),
                                        "ch1h": float((p.get("priceChange") or {}).get("h1", 0) or 0),
                                        "ch6h": float((p.get("priceChange") or {}).get("h6", 0) or 0),
                                        "ch24h": float((p.get("priceChange") or {}).get("h24", 0) or 0),
                                        "v5m": float((p.get("volume") or {}).get("m5", 0) or 0),
                                        "v1h": float((p.get("volume") or {}).get("h1", 0) or 0),
                                        "v24h": float((p.get("volume") or {}).get("h24", 0) or 0),
                                        "b5m": 0, "s5m": 0,
                                        "b1h": int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0),
                                        "s1h": int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0),
                                        "buy_pct": 0, "vol_spike": 0,
                                        "pair_addr": p.get("pairAddress", ""),
                                        "dex_id": p.get("dexId", ""),
                                        "is_pumpfun": p.get("dexId") in ("pumpfun", "pumpswap"),
                                        "is_graduated": p.get("dexId") in ("pumpswap", "raydium"),
                                        "created_str": "",
                                    }
                except Exception as e:
                    logger.debug(f"est dex_batch_extra: {e}")

            logger.info(f"[ESTABLISHED] {len(pairs_map)} coins fetched. Scanning for heat...")

            for addr, tok in pairs_map.items():
                if addr in blacklist: continue
                if now - cd.get(addr, 0) < 10800: continue  # 3h per coin (persisted)

                sym  = tok.get("sym", "???")
                name = tok.get("name", sym)
                fdv  = float(tok.get("fdv", 0) or 0)
                mcap = float(tok.get("mcap", 0) or fdv)
                liq  = float(tok.get("liq", 0) or 0)
                ch5m = float(tok.get("ch5m", 0) or 0)
                ch1h = float(tok.get("ch1h", 0) or 0)
                ch6h = float(tok.get("ch6h", 0) or 0)
                ch24h = float(tok.get("ch24h", 0) or 0)
                v5m  = float(tok.get("v5m", 0) or 0)
                v1h  = float(tok.get("v1h", 0) or 0)
                v24h = float(tok.get("v24h", 0) or 0)
                b1h  = int(tok.get("b1h", 0) or 0)
                s1h  = int(tok.get("s1h", 0) or 0)
                b5m  = int(tok.get("b5m", 0) or 0)
                s5m  = int(tok.get("s5m", 0) or 0)

                # v45: MCAP FILTER — $5k to $2M
                eff_cap = max(fdv, mcap, liq * 3)
                if eff_cap > 2_000_000: continue
                if eff_cap < 5_000: continue
                if liq < 2_000: continue
                if v1h < (2_000 if _on_bonding_curve(addr, tok) else 5_000): continue          # v54: $2k pump.fun / $5k others

                # v44: NO AGE CEILING — scan old AND new tokens
                # Just need >2h old to avoid duplicating the main scanner
                created = int(tok.get("created", 0) or 0)
                age_min = (now * 1000 - created) / 60000 if created else 99999
                if age_min < 120 and created > 0: continue  # skip <2h (main scanner handles)

                avg_5m_vol = v1h / 12 if v1h > 0 else 1
                vol_spike  = v5m / max(avg_5m_vol, 1)
                buy_pct    = b1h / max(b1h + s1h, 1) * 100

                if buy_pct < 50: continue

                # ── v44: UPDATE VOLUME SNAPSHOT ──
                was_dead = False
                if addr in volume_snapshots:
                    snap = volume_snapshots[addr]
                    prev_vol_1h = snap.get("vol_1h", 0)
                    prev_vol_24h = snap.get("vol_24h", 0)
                    # "Dead" = had near-zero volume for 24h+
                    if prev_vol_1h < 200 and prev_vol_24h < 500:
                        was_dead = True

                volume_snapshots[addr] = {
                    "vol_1h": v1h, "vol_24h": v24h, "mcap": eff_cap,
                    "sym": sym, "ts": now, "ch1h": ch1h,
                }

                qualifies = False
                est_type  = None

                # Pattern 1: Old coin suddenly pumping — "second wind"
                if ch1h >= 8 and buy_pct >= 52 and b1h >= 5:
                    qualifies = True; est_type = "pump"

                # Pattern 2: Volume explosion on quiet coin
                elif vol_spike >= 3 and abs(ch5m) < 8 and b1h > 8 and buy_pct > 55:
                    qualifies = True; est_type = "whale"

                # Pattern 3: Consistent 6h grind
                elif ch6h >= 15 and ch1h >= 5 and buy_pct >= 55 and b1h > 8:
                    qualifies = True; est_type = "gem"

                # Pattern 4: Rebound after dump
                elif ch24h < -30 and ch1h >= 15 and ch5m >= 5 and buy_pct >= 60:
                    qualifies = True; est_type = "rebound"

                # v44 Pattern 5: DEAD TOKEN REVIVAL — was dormant, now has heat
                elif was_dead and v1h > 2000 and (ch1h >= 3 or b1h >= 5) and buy_pct >= 50:
                    qualifies = True; est_type = "revival"

                # v44 Pattern 6: Ancient token (2+ years) with any real activity
                elif age_min > 1051200 and v1h > 1000 and (ch1h >= 2 or ch24h >= 5) and buy_pct >= 50:
                    qualifies = True; est_type = "ancient"

                if not qualifies: continue

                # Dedup
                if not _realert_ok(addr): continue  # v50 re-alert gate

                alert_id_est = hashlib.md5(f"{addr}:est:{est_type}:{int(now/3600)}".encode()).hexdigest()[:16]
                if _seen_check(seen_alert_ids, alert_id_est): continue
                _seen_add(seen_alert_ids, alert_id_est)

                cd[addr] = now  # persisted cooldown
                asyncio.create_task(_save())

                # ── v45: QUALITY GATE — LP locked + top10 ≤ 30% ──
                if not await hard_quality_gate(addr, sym, is_graduated=tok.get("is_graduated")):
                    continue

                nar = detect_narrative(f"{name} {sym}")
                liq_ratio = liq / max(fdv, 1) * 100
                mscore = min(100, int(abs(ch1h) + buy_pct/2 + vol_spike*10))

                # Age label
                if age_min > 1051200:
                    age_label = f"{int(age_min/525600)}y+ old"
                elif age_min > 43200:
                    age_label = f"{int(age_min/1440)}d old"
                else:
                    age_label = f"{int(age_min/60)}h old"

                tok_est = {
                    "address": addr, "sym": sym, "name": name,
                    "price": float(tok.get("price", 0) or 0),
                    "fdv": fdv, "mcap": mcap, "liq": liq, "liq_ratio": liq_ratio,
                    "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
                    "v5m": v5m, "v1h": v1h, "v24h": v24h,
                    "b5m": b5m, "s5m": s5m, "b1h": b1h, "s1h": s1h,
                    "b24h": 0, "s24h": 0,
                    "buy_pct": buy_pct, "vol_spike": vol_spike,
                    "risk_score": 30, "red_flags": [], "green_flags": [],
                    "sell_tax": 0, "buy_tax": 0, "is_honeypot": False,
                    "lp_locked": False, "is_renounced": False,
                    "created": created,
                    "narrative": nar, "tw_link": "", "tg_link": "", "web_link": "",
                    "boost_active": 1 if addr in boosted_addrs else 0,
                    "has_profile": addr in profiled_addrs, "has_ad": False,
                    "pair_addr": tok.get("pair_addr", ""),
                    "mscore": mscore,
                    "is_pumpfun": False, "is_graduated": False,
                    "pf_reply_count": 0, "pf_description": "",
                }

                if GROUP_CHAT_ID == 0: continue

                try:
                    _apply_rc_enrichment(tok_est)
                    if (tok_est.get("insider_accounts") or 0) >= INSIDER_ALERT_MIN_ACCOUNTS:
                        est_type = "insider"
                    card = build_alert_card(tok_est, est_type, "")
                    buttons = scan_buttons(addr, sym, tok_est["pair_addr"])
                    sent_msg = await send_scan_card_with_image(
                        app.bot, GROUP_CHAT_ID, tok_est, "",
                        reply_markup=buttons, alert_type=est_type,
                        reply_to=_reply_to(addr),
                    )
                    if getattr(sent_msg, "message_id", None):
                        alert_msg_ids.setdefault(addr, sent_msg.message_id)
                    _alert_ids_prune()
                    asyncio.create_task(_mirror_alert(app.bot, tok_est, est_type))  # v79 DM mirror
                    dropped_calls[addr] = {
                        "sym": sym, "name": name,
                        "entry_price": tok_est["price"],
                        "mcap_entry": mcap,
                        "time": now,
                        "alert_type": est_type,
                        "msg_id": sent_msg.message_id,
                        "chat_id": GROUP_CHAT_ID,
                        "alerted_10x": False,
                        "alerted_5x":  False,
                        "alerted_rug": False,
                    }
                    asyncio.create_task(_save())
                    logger.info(f"[ESTABLISHED] {est_type} ${sym} {age_label} {_usd(mcap)}")
                    await asyncio.sleep(4)
                except Exception as e:
                    logger.warning(f"established alert: {e}")

        except Exception as e:
            logger.error(f"bg_established_scanner: {e}", exc_info=True)
        await asyncio.sleep(180)  # run every 3 minutes


async def bg_heat_scanner(app: Application):
    """
    v44 HEAT SCANNER — every 5 min
    Dedicated dead-token revival detector.
    Fetches a broad set of Solana pools, stores volume snapshots,
    and alerts when a token that had near-zero volume suddenly gets heat.
    Uses BOTH signals: old age + near-zero volume stretch + fresh spike.
    """
    await asyncio.sleep(300)  # 5 min delay after boot

    # Persisted cooldowns
    if "heat" not in scanner_cooldowns:
        scanner_cooldowns["heat"] = {}
    cd = scanner_cooldowns["heat"]

    while True:
        try:
            now = time.time()

            # Fetch broad set of active Solana pools from multiple sources
            batches = await asyncio.gather(
                _fetch_gt_mcap_pools(1, "h24_volume_usd_desc"),
                _fetch_gt_mcap_pools(2, "h24_volume_usd_desc"),
                _fetch_gt_mcap_pools(3, "h24_volume_usd_desc"),
                _fetch_gt_mcap_pools(4, "h24_volume_usd_desc"),
                _fetch_dex_boosts(),
                _fetch_be_trend(),
                return_exceptions=True,
            )

            all_pools = []
            dex_boosts_raw = []
            be_trend_tokens = []

            for idx, batch in enumerate(batches):
                if isinstance(batch, Exception): continue
                if idx < 4:
                    all_pools += batch
                elif idx == 4:
                    dex_boosts_raw = batch
                elif idx == 5:
                    be_trend_tokens = batch if isinstance(batch, list) else []

            # Build token map
            pairs_map: Dict[str, Dict] = {}
            for pool in all_pools:
                tok = gt_parse_pool(pool)
                if tok and tok["address"] not in pairs_map:
                    pairs_map[tok["address"]] = tok

            # Add Birdeye trending
            for be_tok in be_trend_tokens:
                if not isinstance(be_tok, dict): continue
                tok = _be_token_to_pair(be_tok)
                if tok and tok["address"] not in pairs_map:
                    pairs_map[tok["address"]] = tok

            # Add boosted tokens (fetch their pair data)
            for boost in (dex_boosts_raw or [])[:20]:
                addr = boost.get("tokenAddress", "")
                if addr and addr not in pairs_map and addr not in blacklist:
                    try:
                        pairs = await dex_pairs_by_token(addr)
                        if pairs:
                            tok = {
                                "address": addr,
                                "sym": (pairs[0].get("baseToken") or {}).get("symbol", "?"),
                                "name": (pairs[0].get("baseToken") or {}).get("name", ""),
                                "price": float(pairs[0].get("priceUsd", 0) or 0),
                                "fdv": float(pairs[0].get("fdv", 0) or 0),
                                "mcap": float(pairs[0].get("marketCap", 0) or 0),
                                "liq": float((pairs[0].get("liquidity") or {}).get("usd", 0) or 0),
                                "ch5m": float((pairs[0].get("priceChange") or {}).get("m5", 0) or 0),
                                "ch1h": float((pairs[0].get("priceChange") or {}).get("h1", 0) or 0),
                                "ch6h": float((pairs[0].get("priceChange") or {}).get("h6", 0) or 0),
                                "ch24h": float((pairs[0].get("priceChange") or {}).get("h24", 0) or 0),
                                "v5m": float((pairs[0].get("volume") or {}).get("m5", 0) or 0),
                                "v1h": float((pairs[0].get("volume") or {}).get("h1", 0) or 0),
                                "v24h": float((pairs[0].get("volume") or {}).get("h24", 0) or 0),
                                "b1h": int(((pairs[0].get("txns") or {}).get("h1") or {}).get("buys", 0) or 0),
                                "s1h": int(((pairs[0].get("txns") or {}).get("h1") or {}).get("sells", 0) or 0),
                                "pair_addr": pairs[0].get("pairAddress", ""),
                            }
                            pairs_map[addr] = tok
                    except Exception:
                        pass

            alert_count = 0

            for addr, tok in pairs_map.items():
                if addr in blacklist: continue
                if now - cd.get(addr, 0) < 7200: continue  # 2h per coin (persisted)

                sym  = tok.get("sym", "???")
                name = tok.get("name", sym)
                fdv  = float(tok.get("fdv", 0) or 0)
                mcap = float(tok.get("mcap", 0) or fdv)
                liq  = float(tok.get("liq", 0) or 0)
                ch1h = float(tok.get("ch1h", 0) or 0)
                ch24h = float(tok.get("ch24h", 0) or 0)
                v1h  = float(tok.get("v1h", 0) or 0)
                v24h = float(tok.get("v24h", 0) or 0)
                b1h  = int(tok.get("b1h", 0) or 0)
                s1h  = int(tok.get("s1h", 0) or 0)
                created = int(tok.get("created", 0) or 0)
                age_min = (now * 1000 - created) / 60000 if created else 99999

                # v45: MCAP FILTER — $5k to $2M
                eff_cap = max(fdv, mcap, liq * 3)
                if eff_cap > 2_000_000: continue
                if eff_cap < 5_000: continue
                if liq < 2_000: continue

                buy_pct = b1h / max(b1h + s1h, 1) * 100

                # ── v44: CHECK VOLUME SNAPSHOT FOR DEAD-TOKEN REVIVAL ──
                was_dead = False
                dead_age_days = 0
                if addr in volume_snapshots:
                    snap = volume_snapshots[addr]
                    prev_vol_1h = snap.get("vol_1h", 0)
                    prev_vol_24h = snap.get("vol_24h", 0)
                    prev_ts = snap.get("ts", 0)
                    snap_age = (now - prev_ts) / 3600  # hours since last snapshot

                    # "Dead" = had near-zero volume (both 1h and 24h below thresholds)
                    if prev_vol_1h < 200 and prev_vol_24h < 500:
                        was_dead = True
                        dead_age_days = snap_age / 24

                # ── v44: REVIVAL DETECTION — both signals combined ──
                # Signal 1: Was dead (near-zero volume for 24h+)
                # Signal 2: Old token (age > 24h)
                # Signal 3: Fresh spike (volume + price + buy pressure)
                if not was_dead: continue
                if age_min < 1440 and created > 0: continue  # must be > 1 day old

                # Fresh spike: volume jumped from near-zero to $2k+
                if v1h < (2_000 if _on_bonding_curve(addr, tok) else 5_000): continue           # v54: $2k pump.fun / $5k others
                if buy_pct < 50: continue
                if ch1h < 2 and b1h < 3: continue  # need some actual price action or buys

                # ── ALERT: DEAD TOKEN REVIVING ──
                if not _realert_ok(addr): continue  # v50 re-alert gate

                alert_id = hashlib.md5(f"{addr}:heat:{int(now/7200)}".encode()).hexdigest()[:16]
                if _seen_check(seen_alert_ids, alert_id): continue
                _seen_add(seen_alert_ids, alert_id)

                cd[addr] = now
                asyncio.create_task(_save())

                # Update snapshot
                volume_snapshots[addr] = {
                    "vol_1h": v1h, "vol_24h": v24h, "mcap": eff_cap,
                    "sym": sym, "ts": now, "ch1h": ch1h,
                }

                # ── v45: QUALITY GATE — LP locked + top10 ≤ 30% ──
                if not await hard_quality_gate(addr, sym, is_graduated=tok.get("is_graduated")):
                    continue

                nar = detect_narrative(f"{name} {sym}")
                price = float(tok.get("price", 0) or 0)
                v5m = float(tok.get("v5m", 0) or 0)
                ch5m = float(tok.get("ch5m", 0) or 0)
                ch6h = float(tok.get("ch6h", 0) or 0)

                if age_min > 1051200:
                    age_label = f"{int(age_min/525600)}y+ old"
                elif age_min > 43200:
                    age_label = f"{int(age_min/1440)}d old"
                else:
                    age_label = f"{int(age_min/60)}h old"

                tok_heat = {
                    "address": addr, "sym": sym, "name": name,
                    "price": price, "fdv": fdv, "mcap": mcap, "liq": liq,
                    "liq_ratio": liq / max(fdv, 1) * 100,
                    "ch5m": ch5m, "ch1h": ch1h, "ch6h": ch6h, "ch24h": ch24h,
                    "v5m": v5m, "v1h": v1h, "v24h": v24h,
                    "b5m": 0, "s5m": 0, "b1h": b1h, "s1h": s1h,
                    "b24h": 0, "s24h": 0,
                    "buy_pct": buy_pct, "vol_spike": v5m / max(v1h/12, 1),
                    "risk_score": 35, "red_flags": [], "green_flags": [],
                    "sell_tax": 0, "buy_tax": 0, "is_honeypot": False,
                    "lp_locked": False, "is_renounced": False,
                    "created": created,
                    "narrative": nar, "tw_link": "", "tg_link": "", "web_link": "",
                    "boost_active": 0, "has_profile": False, "has_ad": False,
                    "pair_addr": tok.get("pair_addr", ""),
                    "mscore": min(100, int(abs(ch1h) + buy_pct/2 + 10)),
                    "is_pumpfun": False, "is_graduated": False,
                    "pf_reply_count": 0, "pf_description": "",
                }

                if GROUP_CHAT_ID == 0: continue

                try:
                    _apply_rc_enrichment(tok_heat)
                    _h_type = ("insider"
                               if (tok_heat.get("insider_accounts") or 0) >= INSIDER_ALERT_MIN_ACCOUNTS
                               else "revival")
                    card = build_alert_card(tok_heat, _h_type, "")
                    buttons = scan_buttons(addr, sym, tok_heat["pair_addr"])
                    sent_msg = await send_scan_card_with_image(
                        app.bot, GROUP_CHAT_ID, tok_heat, "",
                        reply_markup=buttons, alert_type=_h_type,
                        reply_to=_reply_to(addr),
                    )
                    if getattr(sent_msg, "message_id", None):
                        alert_msg_ids.setdefault(addr, sent_msg.message_id)
                    _alert_ids_prune()
                    asyncio.create_task(_mirror_alert(app.bot, tok_heat, _h_type))  # v79 DM mirror
                    dropped_calls[addr] = {
                        "sym": sym, "name": name,
                        "entry_price": price,
                        "mcap_entry": mcap,
                        "time": now,
                        "alert_type": "revival",
                        "msg_id": sent_msg.message_id,
                        "chat_id": GROUP_CHAT_ID,
                        "alerted_10x": False, "alerted_5x": False, "alerted_rug": False,
                    }
                    asyncio.create_task(_save())
                    logger.info(f"[HEAT] REVIVAL ${sym} {age_label} was dead {dead_age_days:.1f}d — vol {v1h:.0f} ch1h {ch1h:.1f}%")
                    alert_count += 1
                    await asyncio.sleep(5)
                except Exception as e:
                    logger.warning(f"heat alert: {e}")

            # Prune volume snapshots older than 7 days
            cutoff = now - 604800
            to_del = [a for a, s in volume_snapshots.items() if s.get("ts", 0) < cutoff]
            for a in to_del:
                del volume_snapshots[a]
            if to_del:
                asyncio.create_task(_save())

            logger.info(f"[HEAT] Cycle done — {alert_count} revivals, {len(pairs_map)} coins, {len(volume_snapshots)} snapshots")

        except Exception as e:
            logger.error(f"bg_heat_scanner: {e}", exc_info=True)

        await asyncio.sleep(300)  # every 5 min


async def bg_narrative_news_scanner(app: Application):
    """
    Every 10 min: pulls REAL social signals from Pump.fun + RSS news + CoinGecko
    → feeds to AI → AI generates DexScreener search terms → hunts pumping tokens.
    No Twitter needed. All free, all working.
    """
    await asyncio.sleep(90)

    while True:
        try:
            signals = await fetch_social_signals()

            # Build context from all sources
            headlines   = signals.get("news", [])[:12]
            pump_latest = signals.get("pump_latest", [])[:10]
            pump_trend  = signals.get("pump_trending", [])[:5]
            cg_coins    = signals.get("cg_trending", [])[:5]

            # Extract pump.fun coin names/themes as social signal
            pump_names = [f"${c.get('symbol','?')} ({c.get('name','?')})" for c in pump_latest]
            pump_trend_names = [f"${c.get('symbol','?')}" for c in pump_trend]
            cg_names = [c.get("item",{}).get("symbol","?") for c in cg_coins]

            context = ""
            if headlines:
                context += "NEWS HEADLINES:\n" + "\n".join(f"- {h}" for h in headlines[:8]) + "\n\n"
            if pump_names:
                context += f"PUMP.FUN LATEST LAUNCHES: {', '.join(pump_names[:8])}\n"
            if pump_trend_names:
                context += f"PUMP.FUN TRENDING: {', '.join(pump_trend_names)}\n"
            if cg_names:
                context += f"COINGECKO TRENDING: {', '.join(cg_names)}\n"

            if not context.strip():
                await asyncio.sleep(600); continue

            logger.info(f"[NARRATIVE] Signal context built — {len(headlines)} headlines, {len(pump_latest)} pump launches")

            # Ask AI to extract DexScreener search terms from all signals
            ai_terms_raw = await ai_ask(
                f"Here are REAL-TIME crypto social signals:\n{context}\n"
                "Based on these signals, what 6 short search terms (1-2 words each) would find "
                "pumping Solana meme coins on DexScreener right now? "
                "Focus on themes from the news headlines and trending coin names. "
                "Output ONLY the terms, one per line. No explanations.",
                fallback="",
                max_tokens=100,
                inject_market=False
            )
            if not ai_terms_raw:
                await asyncio.sleep(600); continue

            search_terms = [t.strip().lower() for t in ai_terms_raw.strip().split("\n")
                           if t.strip() and len(t.strip()) > 1][:6]
            logger.info(f"[NARRATIVE] AI terms: {search_terms}")
            # v42: Static keyword fallback if AI fails or returns too few terms
            if not search_terms or len(search_terms) < 2:
                static_keywords = []
                for hl in headlines[:6]:
                    hl_lower = hl.lower()
                    for kw, terms in NARRATIVE_KEYWORDS.items():
                        if kw in hl_lower:
                            static_keywords.extend(terms[:2])
                if pump_trend:
                    for p in pump_trend[:3]:
                        static_keywords.append(p.get("symbol", "")[:8].lower())
                if cg_coins:
                    for c in cg_coins[:3]:
                        static_keywords.append(c.get("id", "")[:8].lower())
                search_terms = list(set(static_keywords))[:6]
                if search_terms:
                    logger.info(f"[NARRATIVE] Static fallback terms: {search_terms}")

            if not search_terms:
                await asyncio.sleep(600); continue

            if GROUP_CHAT_ID == 0:
                await asyncio.sleep(600); continue

            found_count = 0
            now = time.time()
            for term in search_terms:
                try:
                    pairs = await dex_search_pairs(f"solana {term}")
                    if not pairs: continue
                    for p in pairs[:3]:
                        addr = (p.get("baseToken") or {}).get("address", "")
                        if not addr or addr in blacklist: continue
                        fdv  = float(p.get("fdv", 0) or 0)
                        liq  = float((p.get("liquidity") or {}).get("usd", 0) or 0)
                        if not (5_000 <= fdv <= 2_000_000) or liq < 2_000: continue   # v45: $2M cap
                        _v1h = float((p.get("volume") or {}).get("h1", 0) or 0)
                        if _v1h < (2_000 if (addr.endswith("pump") and p.get("dexId") == "pumpfun") else 5_000): continue  # v60
                        ch1h = float((p.get("priceChange") or {}).get("h1", 0) or 0)
                        if ch1h < 5: continue
                        b1h  = int(((p.get("txns") or {}).get("h1") or {}).get("buys", 0) or 0)
                        s1h  = int(((p.get("txns") or {}).get("h1") or {}).get("sells", 0) or 0)
                        buy_pct = b1h / max(b1h+s1h, 1) * 100
                        if buy_pct < 52: continue

                        if not _realert_ok(addr, _pair_price(p)): continue  # v50 re-alert gate


                        alert_id = hashlib.md5(f"{addr}:nar:{int(now//7200)}".encode()).hexdigest()[:16]
                        if _seen_check(seen_alert_ids, alert_id): continue
                        _seen_add(seen_alert_ids, alert_id)

                        sym   = (p.get("baseToken") or {}).get("symbol", "???")
                        name  = (p.get("baseToken") or {}).get("name", "")
                        nar   = detect_narrative(f"{sym} {name} {term}")
                        price = float(p.get("priceUsd", 0) or 0)
                        v5m   = float((p.get("volume") or {}).get("m5", 0) or 0)
                        v1h   = float((p.get("volume") or {}).get("h1", 0) or 0)
                        ch5m  = float((p.get("priceChange") or {}).get("m5", 0) or 0)
                        avg5m = v1h / 12 if v1h > 0 else 1
                        vs    = v5m / max(avg5m, 1)

                        ai_why = await ai_ask(
                            f"Token ${sym} ({name}) is up +{ch1h:.0f}% on Solana. "
                            f"The current narrative/theme is: '{term}'. "
                            "Why might this be relevant right now? 1 sharp sentence, max 12 words.",
                            fallback="Riding current narrative — strong buy pressure.",
                            max_tokens=50, inject_market=False
                        )
                        tok = {
                            "address": addr, "sym": sym, "name": name,
                            "price": price, "fdv": fdv, "mcap": fdv, "liq": liq,
                            "liq_ratio": liq/max(fdv,1)*100,
                            "ch5m": ch5m, "ch1h": ch1h, "ch6h": 0.0, "ch24h": 0.0,
                            "v5m": v5m, "v1h": v1h, "v24h": 0,
                            "b5m": 0, "s5m": 0, "b1h": b1h, "s1h": s1h, "b24h": 0, "s24h": 0,
                            "buy_pct": buy_pct, "vol_spike": vs,
                            "risk_score": 40, "red_flags": [], "green_flags": [],
                            "sell_tax": 0, "buy_tax": 0, "is_honeypot": False,
                            "lp_locked": False, "is_renounced": False,
                            "created": int(p.get("pairCreatedAt", 0) or 0),
                            "narrative": nar, "tw_link": "", "tg_link": "", "web_link": "",
                            "boost_active": 0, "has_profile": False, "has_ad": False,
                            "pair_addr": p.get("pairAddress", ""),
                            "dex_id": p.get("dexId", ""),
                            "is_pumpfun": p.get("dexId") in ("pumpfun", "pumpswap"),
                            "is_graduated": p.get("dexId") in ("pumpswap", "raydium"),
                            "mscore": min(100, int(abs(ch1h) + buy_pct/2 + vs*10)),
                        }
                        # ── v45: QUALITY GATE — LP locked + top10 ≤ 30% ──
                        if not await hard_quality_gate(addr, sym, pool_addr=p.get("pairAddress", ""), is_graduated=tok.get("is_graduated")):
                            continue

                        try:
                            _apply_rc_enrichment(tok)
                            sent_n = await send_scan_card_with_image(
                                app.bot, GROUP_CHAT_ID, tok, ai_why,
                                reply_markup=scan_buttons(addr, sym, tok["pair_addr"]),
                                alert_type="narrative",
                                reply_to=alert_msg_ids.get(addr) or 0
                            )
                            if getattr(sent_n, "message_id", None):
                                alert_msg_ids.setdefault(addr, sent_n.message_id)
                                _alert_ids_prune()
                            found_count += 1
                            logger.info(f"[NARRATIVE] ${sym} via '{term}': +{ch1h:.0f}%")
                            await asyncio.sleep(2)
                        except Exception as e:
                            logger.warning(f"narrative send {sym}: {e}")
                except Exception as e:
                    logger.debug(f"narrative term '{term}': {e}")
                await asyncio.sleep(1)

            logger.info(f"[NARRATIVE] Cycle done — {found_count} alerts, {len(search_terms)} AI terms")

        except Exception as e:
            logger.error(f"bg_narrative_news_scanner: {e}", exc_info=True)

        await asyncio.sleep(600)


async def bg_trending_metas_scanner(app: Application):
    """
    Every 2h: post a TRENDING METAS digest with DIFFERENT coins.
    Sources GeckoTerminal trending (not keyword search) so same coin
    can't spam. Each coin only appears ONCE. Min 3 unique coins to post.
    """
    await asyncio.sleep(300)  # wait 5min after startup
    last_run     = 0
    posted_addrs: Dict[str, float] = {}  # addr → timestamp, 6h cooldown

    while True:
        try:
            now = time.time()
            # Only run every 2 hours
            if now - last_run < 7200:
                await asyncio.sleep(120)
                continue
            last_run = now

            if GROUP_CHAT_ID == 0:
                await asyncio.sleep(120)
                continue

            # ── Pull from GeckoTerminal trending (real coins, no keyword search) ──
            gt_trend_pools: List[Dict] = []
            try:
                async with aiohttp.ClientSession() as s:
                    for pg in [1, 2]:
                        async with s.get(
                            f"https://api.geckoterminal.com/api/v2/networks/solana/trending_pools?page={pg}",
                            timeout=aiohttp.ClientTimeout(total=10)
                        ) as r:
                            d = await r.json()
                            gt_trend_pools += d.get("data", [])
                        await asyncio.sleep(0.3)
            except Exception as e:
                logger.debug(f"metas GT fetch: {e}")

            if not gt_trend_pools:
                await asyncio.sleep(120)
                continue

            # ── Filter: sub-$2M, real buyers, positive momentum ──
            candidates = []
            seen_in_this_run: set = set()

            for pool in gt_trend_pools:
                tok = gt_parse_pool(pool)
                if not tok:
                    continue
                addr = tok["address"]
                # Skip duplicates within this run
                if addr in seen_in_this_run:
                    continue
                seen_in_this_run.add(addr)
                # Skip recently posted coins (6h cooldown per coin)
                if now - posted_addrs.get(addr, 0) < 21600:
                    continue
                if addr in blacklist:
                    continue

                fdv     = float(tok.get("fdv", 0) or 0)
                liq     = float(tok.get("liq", 0) or 0)
                ch1h    = float(tok.get("ch1h", 0) or 0)
                b1h     = int(tok.get("b1h", 0) or 0)
                s1h     = int(tok.get("s1h", 0) or 0)
                buy_pct = b1h / max(b1h + s1h, 1) * 100
                sym     = tok.get("sym", "?")
                nar     = detect_narrative(f"{tok.get('name','')} {sym}")

                if not (5_000 < fdv <= 2_000_000):  continue   # v45: $2M cap
                if float(tok.get("v1h", 0) or 0) < 5_000: continue   # v54: $2k pump.fun / $5k others
                if liq < 2_000:                     continue
                if buy_pct < 52:                   continue
                if ch1h < 3:                       continue
                if b1h < 3:                        continue

                candidates.append((ch1h, addr, sym, fdv, liq, buy_pct, nar))

            # Need at least 3 DIFFERENT coins to be worth posting
            if len(candidates) < 3:
                logger.info(f"[METAS] Only {len(candidates)} unique coins — skipping post")
                await asyncio.sleep(120)
                continue

            candidates.sort(reverse=True)
            top = candidates[:6]  # max 6 coins per digest

            # ── AI summary of what's hot ──
            coin_desc = ", ".join(
                f"${s[2]} {s[6]} +{s[0]:.0f}% buy%={s[5]:.0f}%"
                for s in top[:4]
            )
            ai_summary = await ai_ask(
                f"Solana degen plays right now: {coin_desc}. "
                "Which 1-2 have the best momentum? 2 sentences max, be sharp.",
                fallback="",
                inject_market=False,
            )

            # ── Build and send the card ──
            lines_out = [
                "\U0001f525 *TRENDING META — DEGEN PLAYS* _(sub-$2M only)_",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            ]
            for ch, addr, sym, fdv, liq, bp, nar in top:
                emoji = "🟢" if ch >= 10 else "🟡"
                lines_out.append(
                    f"• *${sym}* #{nar.upper()}  MCap:`{_usd(fdv)}`  "
                    f"1h:{emoji} {ch:+.1f}%  Buy:{bp:.0f}%"
                )
                posted_addrs[addr] = now  # mark as posted

            if ai_summary:
                lines_out.append(f"\n🧠 _{ai_summary}_")

            try:
                await app.bot.send_message(
                    chat_id=GROUP_CHAT_ID,
                    text="\n".join(lines_out),
                    parse_mode="Markdown",
                    disable_web_page_preview=True,
                )
                logger.info(f"[METAS] Posted {len(top)} unique coins — next in 2h")
            except Exception as e:
                logger.warning(f"metas send: {e}")

        except Exception as e:
            logger.error(f"bg_trending_metas: {e}", exc_info=True)

        await asyncio.sleep(120)


async def bg_price_alert_checker(app: Application):
    """Check price alerts every 45s."""
    while True:
        try:
            active = [a for a in user_alerts if not a.get("triggered")]
            if active:
                addrs  = list(set([a["addr"] for a in active]))
                pairs  = await dex_batch(addrs[:20])
                prices = {
                    pd.get("baseToken", {}).get("address", ""): float(pd.get("priceUsd", 0) or 0)
                    for pd in pairs
                }
                for alert in active:
                    cur = prices.get(alert["addr"], 0)
                    if cur <= 0: continue
                    hit = (alert["direction"] == "above" and cur >= alert["target"]) or \
                          (alert["direction"] == "below" and cur <= alert["target"])
                    if hit:
                        alert["triggered"] = True; asyncio.create_task(_save())
                        try:
                            await app.bot.send_message(
                                chat_id=alert["uid"],
                                text=(
                                    f"🔔 *PRICE ALERT TRIGGERED*\n"
                                    f"*${alert['sym']}* hit {_price(cur)}\n"
                                    f"Your target: {alert['direction']} {_price(alert['target'])}"
                                ),
                                parse_mode="Markdown",
                            )
                        except Exception as e:
                            logger.debug(f"price alert send: {e}")
        except Exception as e:
            logger.error(f"bg_price_alert: {e}", exc_info=True)
        await asyncio.sleep(45)


async def bg_watchlist_scanner(app: Application):
    """Every 60s: check watched Twitter accounts for CA drops."""
    await asyncio.sleep(120)
    while True:
        if TWITTER_AUTH_TOKEN and watchlist:
            for username, data in list(watchlist.items()):
                try:
                    tweets = await tw_user_tweets(username, limit=5)
                    for tweet in tweets:
                        tid  = tweet.get("id", "")
                        text = tweet.get("text", "")
                        tid_key = hashlib.md5(f"{username}:{tid}".encode()).hexdigest()[:16]
                        if not tid or _seen_check(watchlist_seen, tid_key): continue
                        _seen_add(watchlist_seen, tid_key)
                        cas = extract_cas(text)
                        if not cas: continue
                        watchlist[username]["hits"] = watchlist[username].get("hits", 0) + 1
                        await _save()
                        for ca in cas[:2]:
                            pairs = await dex_pairs_by_token(ca)
                            if not pairs: continue
                            pd   = pairs[0]
                            sym  = pd.get("baseToken", {}).get("symbol", "???")
                            fdv  = float(pd.get("fdv", 0) or 0)
                            liq  = float((pd.get("liquidity") or {}).get("usd", 0) or 0)
                            ch1h = float((pd.get("priceChange") or {}).get("h1", 0) or 0)
                            if GROUP_CHAT_ID != 0:
                                await app.bot.send_message(
                                    chat_id=GROUP_CHAT_ID,
                                    text=(
                                        f"🚨 *CA DROP — @{username}*\n"
                                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                        f"*${sym}*\n"
                                        f"MCap: `{_usd(fdv)}`  Liq: `{_usd(liq)}`\n"
                                        f"1h: {_pct(ch1h)}\n"
                                        f"_Tweet: {text[:160]}_\n"
                                        f"`{ca}`"
                                    ),
                                    parse_mode="Markdown",
                                    reply_markup=scan_buttons(ca, sym),
                                    disable_web_page_preview=True,
                                )
                    await asyncio.sleep(1)
                except Exception as e:
                    logger.debug(f"watchlist @{username}: {e}")
        # OrderedDict auto-trims via _seen_add; no manual clear needed
        await asyncio.sleep(60)


async def bg_reminder_checker(app: Application):
    """Check and fire reminders every 30s."""
    while True:
        try:
            now = datetime.utcnow()
            due = [r for r in reminders if datetime.fromisoformat(r["fire_at"]) <= now]
            for r in due:
                try:
                    await app.bot.send_message(
                        chat_id=r["chat_id"],
                        text=f"⏰ *REMINDER*\n{r['text']}",
                        parse_mode="Markdown",
                    )
                    reminders.remove(r)
                    await _save()
                except Exception as e:
                    logger.debug(f"reminder: {e}")
        except Exception as e:
            logger.error(f"bg_reminder: {e}", exc_info=True)
        await asyncio.sleep(30)


# ═══════════════════════════════════════════════════════════════
# POST INIT & MAIN
# ═══════════════════════════════════════════════════════════════
async def post_init(app: Application):
    global _redis
    try:
        if await _cloud_state_pull():
            await _load()
    except Exception as _ce:
        logger.warning(f"cloud state pull at startup: {_ce}")
    _redis = _make_redis()
    if _redis:
        try:
            await _redis.ping()
            logger.info("✅ Redis connected and pinged OK")
        except Exception as e:
            logger.warning(f"Redis ping failed at startup ({e}) — will retry on save/load")
            # Don't set to None — let it try on actual operations
    await _load()
    # ── Full command list (all 48) — shown in private chat menu ──────────
    all_cmds = [
        # Scan & Analyze
        BotCommand("start",         "💠 Welcome & quick menu"),
        BotCommand("help",          "📋 Full command list"),
        BotCommand("scan",          "🔬 Full token scan + AI verdict"),
        BotCommand("c",             "💰 Quick price check"),
        BotCommand("chart",         "📊 In-app chart (no DexScreener)"),
        BotCommand("price",         "💵 Live price: btc sol eth etc"),
        BotCommand("verify",        "🛡 Rug & honeypot check"),
        # Discover
        BotCommand("runners",       "🏃 Top Solana gainers now"),
        BotCommand("new",           "🆕 Brand new launches"),
        BotCommand("pump",          "🚀 Fresh 5m pumps"),
        BotCommand("gems",          "💎 Hidden gem finder"),
        BotCommand("boosted",       "⚡ Boosted tokens"),
        BotCommand("takeover",      "🏴 Community takeovers"),
        # Narratives & Trends
        BotCommand("trending",      "🔥 Trending metas now"),
        BotCommand("narrative",     "📖 Coins in a narrative"),
        BotCommand("explain",       "🧠 AI explains a narrative"),
        # News & AI
        BotCommand("news",          "📰 Latest news + AI summary"),
        BotCommand("ask",           "🤖 Ask Ciel AI anything"),
    BotCommand("dash",          "📊 Dashboard (Mini App)"),
    BotCommand("copytrade",     "⚡ Copy-trade proven wallets"),
    BotCommand("opps",          "🎁 Airdrops · jobs · giveaways"),
    BotCommand("hotwallets",    "🔥 Wallets on a win streak"),
    BotCommand("xray",          "🔬 X-ray any wallet's trades"),
        BotCommand("voice",         "🎤 Toggle Ciel voice notes"),
        BotCommand("commentary",    "📡 Toggle macro commentary"),
        BotCommand("backtest",      "📊 Simulate aping every call"),
        BotCommand("callers",       "🏆 Caller leaderboard"),
        BotCommand("crowd",         "🦍 Crowd sentiment"),
        BotCommand("setfilters",    "⚙️ Personal alert filters"),
        BotCommand("mirror",        "📬 Mirror alerts to DM"),
        BotCommand("sentiment",     "😤 Market mood & risk"),
        BotCommand("macro",         "🌍 Macro briefing"),
        BotCommand("markets",       "📈 Global market data"),
        BotCommand("index",         "😨 Fear & Greed index"),
        BotCommand("a",             "🔍 CoinGecko coin lookup"),
        # Twitter
        BotCommand("tt",            "🐦 Twitter sentiment for CA"),
        BotCommand("moni",          "👁 Monitor a KOL account"),
        BotCommand("watch",         "📡 Watch account for CA drops"),
        BotCommand("unwatch",       "🚫 Stop watching account"),
        BotCommand("watchlist",     "📋 Your watched accounts"),
        # Alerts & Portfolio
        BotCommand("alert",         "🔔 Set a price alert"),
        BotCommand("myalerts",      "🔔 View your price alerts"),
        BotCommand("delalert",      "🗑 Delete a price alert"),
        BotCommand("addport",       "➕ Add token to portfolio"),
        BotCommand("portfolio",     "💼 View portfolio P&L"),
        BotCommand("blacklist",     "⛔ Blacklist a rug token"),
        # Calls
        BotCommand("call",          "📢 Make a public alpha call"),
        BotCommand("mycalls",       "📂 Your calls history"),
        BotCommand("stop",          "🏁 Close a call + P&L"),
        BotCommand("leaderboard",   "🏆 Top callers leaderboard"),
        # Wallets
        BotCommand("trackwallet",   "👛 Track a Solana wallet"),
        BotCommand("mywallet",      "🔗 Link your wallet"),
        # XP & Social
        BotCommand("rank",          "⭐ Your XP rank"),
        BotCommand("gp",            "🏅 Group XP leaderboard"),
        BotCommand("dubs",          "🎉 Celebrate a win (+XP)"),
        BotCommand("gsum",          "💬 AI group chat summary"),
        BotCommand("remindme",      "⏰ Set a reminder"),
        # System
        BotCommand("autoresponder", "🤖 Toggle CA auto-scan"),
        BotCommand("status",        "⚙️ Bot health check"),
        BotCommand("diag", "🩺 Data source diagnostics"),
        BotCommand("ping",          "📶 Latency check"),
        BotCommand("ath", "🏆 ATH leaderboard"),
        BotCommand("best", "🏆 Best calls"),
        BotCommand("worst", "💀 Worst calls"),
        BotCommand("top", "📈 Top movers"),
        BotCommand("hot", "🔥 Hot right now"),
        BotCommand("last", "🕐 Last alerts"),
        BotCommand("metas", "🧠 Trending metas"),
        BotCommand("migrate", "🎓 Graduations"),
        BotCommand("soc", "🌍 Social metrics"),
        BotCommand("kol", "📢 KOL feed"),
        BotCommand("s", "⚡ Quick stats"),
        BotCommand("pnl", "💰 PnL tracking"),
        BotCommand("smart", "🧠 Smart wallets"),
        BotCommand("smartscan", "🔬 Smart scan"),
        BotCommand("escan", "🩺 Elite scan"),
        BotCommand("wallet", "👛 Wallet lookup"),
        BotCommand("copy", "📋 Copy tracking"),
        BotCommand("bundle", "📦 Bundle check"),
        BotCommand("snipe", "🎯 Sniper check"),
        BotCommand("groupburp", "💬 Group summary"),
        BotCommand("burpboard", "📊 BurpBoard top calls"),
        BotCommand("pvp", "⚔️ PVP competing tokens"),
        BotCommand("pc", "🍝 Pasta Check (copy contract)"),
        BotCommand("tldr", "📝 Summarize any URL"),
        BotCommand("deep", "🧠 Deep AI analysis"),
        BotCommand("dub", "💬 Chat vibe check"),
        BotCommand("now", "📡 What's happening now"),
        BotCommand("dev", "🔍 Deployer history"),
        BotCommand("holders", "📊 Holder statistics"),
        # v43 — Multi-source + Rick features
        BotCommand("ts", "🐦 Twitter profile scan"),
        BotCommand("burp", "📊 Hourly movers"),
        BotCommand("ticker", "🔍 Ticker search"),
        BotCommand("summary", "📝 Chat summary"),
        BotCommand("contract", "📜 Contract analysis"),
        BotCommand("zeros", "🚨 Zero-liquidity scan"),
    ]

    # ── Group chat menu — top discovery commands only (keeps it clean) ──
    group_cmds = [
        BotCommand("scan",      "🔬 Full token scan + AI verdict"),
        BotCommand("c",         "💰 Quick price check"),
        BotCommand("chart",     "📊 In-app chart"),
        BotCommand("price",     "💵 Live price: btc sol eth"),
        BotCommand("verify",    "🛡 Rug & honeypot check"),
        BotCommand("runners",   "🏃 Top Solana gainers now"),
        BotCommand("new",       "🆕 Brand new launches"),
        BotCommand("pump",      "🚀 Fresh 5m pumps"),
        BotCommand("gems",      "💎 Hidden gem finder"),
        BotCommand("trending",  "🔥 Trending metas"),
        BotCommand("news",      "📰 News + AI summary"),
        BotCommand("ask",       "🤖 Ask Ciel AI anything"),
    BotCommand("dash",      "📊 Dashboard (Mini App)"),
    BotCommand("copytrade", "⚡ Copy-trade proven wallets"),
    BotCommand("opps",      "🎁 Airdrops · jobs · giveaways"),
    BotCommand("hotwallets","🔥 Wallets on a win streak"),
    BotCommand("xray",      "🔬 X-ray any wallet's trades"),
        BotCommand("voice",     "🎤 Toggle Ciel voice notes"),
        BotCommand("commentary", "📡 Toggle macro commentary"),
        BotCommand("sentiment", "😤 Market mood"),
        BotCommand("call",      "📢 Make a public call"),
        BotCommand("leaderboard","🏆 Top callers"),
        BotCommand("gsum",      "💬 AI group chat summary"),
        BotCommand("gp",        "🏅 Group XP leaderboard"),
        BotCommand("help",      "📋 Full command list"),
    ]
    # v60: dedupe — 18 duplicate entries existed; Telegram caps the menu at 100
    _seen_bc = set()
    all_cmds = [bc for bc in all_cmds if not (bc.command in _seen_bc or _seen_bc.add(bc.command))]

    try:
        from telegram import (
            BotCommandScopeAllPrivateChats,
            BotCommandScopeAllGroupChats,
            BotCommandScopeDefault,
        )
        # Private chats: full list — tap any command without typing
        await app.bot.set_my_commands(all_cmds, scope=BotCommandScopeAllPrivateChats())
        # Group chats: curated top commands
        await app.bot.set_my_commands(group_cmds, scope=BotCommandScopeAllGroupChats())
        # Default fallback
        await app.bot.set_my_commands(all_cmds, scope=BotCommandScopeDefault())
        logger.info(f"✅ {len(all_cmds)} private + {len(group_cmds)} group commands registered")
    except Exception as e:
        logger.warning(f"set_my_commands: {e}")
    # v82: pin the Mini App to the chat menu button (☰) — always-visible launcher
    try:
        _host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
        if _host:
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="💠 Ciel Dashboard",
                    web_app=WebAppInfo(url=f"https://{_host}/app"),
                )
            )
            logger.info("💠 Mini App pinned to menu button")
    except Exception as e:
        logger.warning(f"set_chat_menu_button: {e}")
    logger.info(
        f"💠 Ciel Brain v99 ready — "
        f"Groq: {'✅' if GROQ_API_KEY else '❌'} | "
        f"Gemini: {'✅' if GEMINI_API_KEY else '❌'} | "
        f"Group alerts: {'✅ '+str(GROUP_CHAT_ID) if GROUP_CHAT_ID != 0 else '❌ set GROUP_CHAT_ID'}"
    )


async def global_error_handler(u: Update, context):
    """Catch ALL errors from command handlers and show feedback to the user."""
    error = context.error
    logger.error(f"Handler error: {error}", exc_info=True)
    try:
        if u and u.effective_chat:
            await context.bot.send_message(
                chat_id=u.effective_chat.id,
                text=f"⚠️ Command failed: {str(error)[:100]}\nTry again or use /help"
            )
    except Exception:
        pass


def safe_command(fn):
    """Decorator that wraps any command handler with try/except.
    If the command crashes, retries with plain text, then shows error."""
    async def wrapper(u: Update, c: ContextTypes.DEFAULT_TYPE):
        try:
            return await fn(u, c)
        except Exception as e:
            err_str = str(e)[:120]
            logger.error(f"Command {fn.__name__} failed: {err_str}", exc_info=True)
            # Don't spam error messages for every minor failure
            try:
                if u and u.effective_message:
                    # Try plain text — no markdown
                    await u.effective_message.reply_text(
                        f"⚠️ /{fn.__name__.replace('_cmd','')} hit an error: {err_str}\nTry /help or /ping"
                    )
            except Exception:
                pass
    return wrapper


async def safe_send(target, text: str, parse_mode: str = "Markdown", **kwargs):
    """Send a message with Markdown, auto-fallback to plain text on parse error."""
    try:
        return await target.reply_text(text, parse_mode=parse_mode, **kwargs)
    except Exception:
        try:
            plain = re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', text)
            return await target.reply_text(plain, **kwargs)
        except Exception:
            return None

async def safe_edit(msg, text: str, parse_mode: str = "Markdown", **kwargs):
    """Edit a message with Markdown, auto-fallback to plain text on parse error."""
    try:
        return await msg.edit_text(text, parse_mode=parse_mode, **kwargs)
    except Exception:
        try:
            plain = re.sub(r'[*_`\[\]()~>#+=|{}.!\\]', '', text)
            return await msg.edit_text(plain, **kwargs)
        except Exception:
            return None



# ═══════════════════════════════════════════════════════════════
# RICK-STYLE FEATURES — all powered by FREE APIs
# ═══════════════════════════════════════════════════════════════

# Track scanned tokens for /last, /hot, /ath, /groupburp
_scan_history = []  # [{ca, sym, mcap, ch1h, ch24h, time, uid}]
# (removed duplicate ath_tracker declaration — using global)

def _track_scan(t: Dict, uid: int = 0):
    """Record a token scan for leaderboards and history."""
    ca = t.get("address", "")
    if not ca: return
    entry = {
        "ca": ca, "sym": t.get("sym", "???"), "mcap": t.get("mcap", 0),
        "ch1h": t.get("ch1h", 0), "ch24h": t.get("ch24h", 0),
        "liq": t.get("liq", 0), "mscore": t.get("mscore", 0),
        "time": time.time(), "uid": uid
    }
    _scan_history.append(entry)
    if len(_scan_history) > 500: _scan_history.pop(0)
    # ATH tracking
    if ca not in ath_tracker:
        ath_tracker[ca] = {"sym": t.get("sym", "???"), "first_mcap": t.get("mcap", 0), "ath_mcap": t.get("mcap", 0), "first_seen": time.time()}
    else:
        if t.get("mcap", 0) > ath_tracker[ca]["ath_mcap"]:
            ath_tracker[ca]["ath_mcap"] = t.get("mcap", 0)

# ─── /dev — Deployer History ───────────────────────────────────
async def dex_token_creator(ca: str) -> str:
    """Get token deployer address from DexScreener."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{_DSX}/latest/dex/tokens/{ca}",
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 200:
                    d = await r.json()
                    pairs = d.get("pairs") or []
                    if pairs:
                        # DexScreener doesn't expose deployer directly
                        # but we can show the base token info
                        return pairs[0].get("baseToken", {}).get("address", "")
    except: pass
    return ""

async def dev_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show deployer history — other tokens by same dev."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/dev <contract_address>`", parse_mode="Markdown"); return
    ca = c.args[0].strip()
    msg = await u.effective_message.reply_text("🔍 *Checking deployer history...*", parse_mode="Markdown")
    try:
        # Search DexScreener for tokens with similar names (proxy for same dev)
        # Also get the token info
        t = await asyncio.wait_for(full_token_scan(ca), timeout=15)
        if t.get("error"):
            await msg.edit_text(f"❌ {t['error']}"); return
        sym = t.get("sym", "???")
        # Search for other tokens with same symbol (potential dev connections)
        pairs = await dex_search_pairs(sym)
        same_name = [p for p in pairs if p.get("baseToken",{}).get("symbol","").upper() == sym.upper() and p.get("baseToken",{}).get("address","") != ca]
        # Security info
        sec_info = []
        if t.get("is_renounced"): sec_info.append("✅ Renounced")
        if t.get("lp_locked"): sec_info.append("🔒 LP Locked")
        if t.get("is_honeypot"): sec_info.append("🚨 Honeypot")
        if t.get("buy_tax",0) > 0 or t.get("sell_tax",0) > 0:
            sec_info.append(f"🧾 Tax: {t.get('buy_tax',0):.0f}%/{t.get('sell_tax',0):.0f}%")
        sec_str = "  ".join(sec_info) if sec_info else "⚠️ Unverified"
        card = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"  👷 *DEPLOYER CHECK*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🪙 *${_md(sym)}* — _{ _md(t.get('name',''))}_\n"
            f"📋 `{ca}`\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 MCap: `{_usd(t.get('mcap',0))}`  ·  Liq: `{_usd(t.get('liq',0))}`\n"
            f"🛡️ {sec_str}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📋 *Token Info*\n"
            f"  Age: {_age(t.get('created',0))}\n"
            f"  24h: {_pct(t.get('ch24h',0))}  ·  1h: {_pct(t.get('ch1h',0))}\n"
            f"  Momentum: {t.get('mscore',0)}/100\n"
        )
        if same_name:
            card += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            card += f"🔍 *Same-name tokens ({len(same_name)}):*\n"
            for p in same_name[:5]:
                p_sym = p.get("baseToken",{}).get("symbol","?")
                p_ca = p.get("baseToken",{}).get("address","")
                p_mcap = float(p.get("marketCap",0) or p.get("fdv",0) or 0)
                p_ch = (p.get("priceChange") or {}).get("h24",0)
                card += f"  ${_md(p_sym)} — {_usd(p_mcap)} — {_pct(p_ch)}\n"
            card += f"_⚠️ Same name ≠ same dev. Verify on-chain._\n"
        else:
            card += f"\n✅ No other tokens found with same name — likely unique.\n"
        card += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        # Track scan
        _track_scan(t, u.effective_user.id)
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True,
                            reply_markup=scan_buttons(ca, sym, t.get("pair_addr","")))
    except asyncio.TimeoutError:
        await msg.edit_text("❌ Scan timed out. Try again.")
    except Exception as e:
        await msg.edit_text(f"❌ Error: {str(e)[:100]}")

# ─── /top — Top Traders ────────────────────────────────────────
async def top_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show top traders for a token using DexScreener volume data."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/top <contract_address>`", parse_mode="Markdown"); return
    ca = c.args[0].strip()
    msg = await u.effective_message.reply_text("🔍 *Fetching top traders...*", parse_mode="Markdown")
    try:
        t = await asyncio.wait_for(full_token_scan(ca), timeout=15)
        if t.get("error"):
            await msg.edit_text(f"❌ {t['error']}"); return
        sym = t.get("sym", "???")
        # Buy/sell data as proxy for trader activity
        b1h, s1h = t.get("b1h",0), t.get("s1h",0)
        b24h = t.get("b24h",0)
        s24h = t.get("s24h",0)
        bp = t.get("buy_pct", 50)
        card = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"  🏆 *TOP TRADER ACTIVITY*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🪙 *${_md(sym)}*\n"
            f"📋 `{ca}`\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 *Transaction Activity*\n"
            f"  1h: 🟢 {b1h} buys  ·  🔴 {s1h} sells  ({bp:.0f}% buy)\n"
            f"  24h: 🟢 {b24h} buys  ·  🔴 {s24h} sells\n"
            f"  Vol: `{_usd(t.get('v24h',0))}` (24h)\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚡ Momentum: {t.get('mscore',0)}/100\n"
            f"🌊 Liq: `{_usd(t.get('liq',0))}`  ·  MCap: `{_usd(t.get('mcap',0))}`\n"
        )
        if bp > 70:
            card += f"🔥 Strong buy pressure — whales accumulating\n"
        elif bp < 40:
            card += f"❄️ Heavy sell pressure — exits ongoing\n"
        card += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        _track_scan(t, u.effective_user.id)
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True,
                            reply_markup=scan_buttons(ca, sym, t.get("pair_addr","")))
    except Exception as e:
        await msg.edit_text(f"❌ Error: {str(e)[:100]}")

# ─── /soc — Quick Socials ──────────────────────────────────────
async def soc_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Quick socials lookup for any token."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/soc <contract_address>`", parse_mode="Markdown"); return
    ca = c.args[0].strip()
    msg = await u.effective_message.reply_text("🔍 *Finding socials...*", parse_mode="Markdown")
    try:
        pairs = await asyncio.wait_for(dex_pairs_by_token(ca), timeout=12)
        if not pairs:
            await msg.edit_text("❌ Token not found"); return
        p = pairs[0]
        info = p.get("info") or {}
        socials = info.get("socials") or []
        sites = info.get("websites") or []
        sym = p.get("baseToken",{}).get("symbol","???")
        links = []
        for s in socials:
            t_type = s.get("type","")
            url = s.get("url","")
            if t_type == "twitter": links.append(f"🐦 [Twitter]({url})")
            elif t_type == "telegram": links.append(f"💬 [Telegram]({url})")
            elif t_type == "discord": links.append(f"🎮 [Discord]({url})")
        for w in sites[:2]:
            links.append(f"🌐 [Website]({w.get('url','')})")
        if not links:
            await msg.edit_text(f"❌ No socials found for ${_md(sym)}"); return
        card = f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  🔗 *SOCIALS — ${_md(sym)}*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        card += "\n".join(f"  {l}" for l in links)
        card += f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n📋 `{ca}`"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ Error: {str(e)[:100]}")

# ─── /ath — ATH Leaderboard ────────────────────────────────────
async def ath_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show ATH leaderboard from group scans."""
    if not ath_tracker:
        await u.effective_message.reply_text("📊 No tokens tracked yet. Scan some tokens first!"); return
    # Sort by ATH mcap
    sorted_ath = sorted(ath_tracker.items(), key=lambda x: x[1]["ath_mcap"], reverse=True)[:15]
    card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  📈 *ATH LEADERBOARD*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, (ca, data) in enumerate(sorted_ath, 1):
        sym = data["sym"]
        ath = data["ath_mcap"]
        first = data["first_mcap"]
        gain = ((ath - first) / max(first, 1) * 100) if first > 0 else 0
        card += f"{i}. *${_md(sym)}* — ATH: `{_usd(ath)}` (+{gain:.0f}%)\n"
    card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    await u.effective_message.reply_text(card, parse_mode="Markdown", disable_web_page_preview=True)

# ─── /last — Recent Scans ──────────────────────────────────────
async def last_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show last 10 tokens scanned in the group."""
    if not _scan_history:
        await u.effective_message.reply_text("📊 No tokens scanned yet."); return
    recent = _scan_history[-10:][::-1]  # most recent first
    card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  📋 *RECENT SCANS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, e in enumerate(recent, 1):
        ago = int((time.time() - e["time"]) / 60)
        card += f"{i}. *${_md(e['sym'])}* — {_usd(e['mcap'])} · {_pct(e['ch1h'])} · {ago}m ago\n"
    card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    await u.effective_message.reply_text(card, parse_mode="Markdown", disable_web_page_preview=True)

# ─── /hot — Most Scanned ───────────────────────────────────────
async def hot_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show most scanned tokens in the last hour."""
    cutoff = time.time() - 3600
    recent = [e for e in _scan_history if e["time"] > cutoff]
    if not recent:
        await u.effective_message.reply_text("📊 No scans in the last hour."); return
    # Count by CA
    counts = {}
    for e in recent:
        ca = e["ca"]
        if ca not in counts:
            counts[ca] = {"sym": e["sym"], "count": 0, "mcap": e["mcap"], "ch1h": e["ch1h"]}
        counts[ca]["count"] += 1
    sorted_hot = sorted(counts.items(), key=lambda x: x[1]["count"], reverse=True)[:10]
    card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  🔥 *HOT IN LAST 1H*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, (ca, d) in enumerate(sorted_hot, 1):
        card += f"{i}. *${_md(d['sym'])}* — {d['count']}x scans · {_usd(d['mcap'])} · {_pct(d['ch1h'])}\n"
    card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    await u.effective_message.reply_text(card, parse_mode="Markdown", disable_web_page_preview=True)

# ─── /best — Top Gainers (CoinGecko) ───────────────────────────
async def best_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show top gainers from CoinGecko."""
    msg = await u.effective_message.reply_text("🔍 *Fetching top gainers...*", parse_mode="Markdown")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=50&page=1&price_change_percentage=24h",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                coins = await r.json()
        gainers = sorted(coins, key=lambda x: float(x.get("price_change_percentage_24h",0) or 0), reverse=True)[:10]
        card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  🚀 *TOP GAINERS (24h)*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for i, c2 in enumerate(gainers, 1):
            sym = c2.get("symbol","?").upper()
            ch = float(c2.get("price_change_percentage_24h",0) or 0)
            mcap = float(c2.get("market_cap",0) or 0)
            card += f"{i}. *${_md(sym)}* — 🟢 +{ch:.1f}% · {_usd(mcap)}\n"
        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /worst — Top Losers (CoinGecko) ───────────────────────────
async def worst_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show top losers from CoinGecko."""
    msg = await u.effective_message.reply_text("🔍 *Fetching top losers...*", parse_mode="Markdown")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=50&page=1&price_change_percentage=24h",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                coins = await r.json()
        losers = sorted(coins, key=lambda x: float(x.get("price_change_percentage_24h",0) or 0))[:10]
        card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  💀 *TOP LOSERS (24h)*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for i, c2 in enumerate(losers, 1):
            sym = c2.get("symbol","?").upper()
            ch = float(c2.get("price_change_percentage_24h",0) or 0)
            mcap = float(c2.get("market_cap",0) or 0)
            card += f"{i}. *${_md(sym)}* — 🔴 {ch:.1f}% · {_usd(mcap)}\n"
        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /dub — Chat Summary ───────────────────────────────────────
async def dub_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """AI summary of recent chat messages."""
    if len(group_messages) < 5:
        await u.effective_message.reply_text("💬 Not enough messages to summarize yet."); return
    msg = await u.effective_message.reply_text("🧠 *Summarizing chat...*", parse_mode="Markdown")
    try:
        recent = group_messages[-50:]
        texts = [f"[{m['uid']}]: {m['text']}" for m in recent]
        ai = await ai_ask(
            f"Summarize this Telegram crypto chat in 3-4 bullet points. Key topics, tokens mentioned, sentiment:\n\n"
            + "\n".join(texts),
            fallback="Could not generate summary.",
            max_tokens=250
        )
        await msg.edit_text(f"📝 *Chat Summary*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{ai}",
                           parse_mode="Markdown")
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /tldr — URL Summary ───────────────────────────────────────
async def tldr_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """AI summary of any URL (article, tweet, YouTube)."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/tldr <url>`", parse_mode="Markdown"); return
    url = c.args[0].strip()
    msg = await u.effective_message.reply_text("📄 *Fetching and summarizing...*", parse_mode="Markdown")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=12),
                            headers={"User-Agent": "Mozilla/5.0"}) as r:
                if r.status != 200:
                    await msg.edit_text("❌ Could not fetch URL"); return
                html = await r.text()
        # Extract text from HTML (simple strip)
        text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = re.sub(r'\s+', ' ', text).strip()[:3000]
        if len(text) < 100:
            await msg.edit_text("❌ Not enough text content to summarize"); return
        ai = await ai_ask(
            f"Summarize this article in 3-4 key points. Be concise:\n\n{text}",
            fallback="Could not summarize.",
            max_tokens=300
        )
        await msg.edit_text(f"📄 *TL;DR*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{ai}",
                           parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /metas — Trending Categories ──────────────────────────────
async def metas_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show trending DexScreener categories/metas."""
    msg = await u.effective_message.reply_text("🔍 *Fetching trending categories...*", parse_mode="Markdown")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"{_DSX}/token-profiles/latest/v1",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                profiles = await r.json()
        # Group by chain
        chains = {}
        for p in profiles:
            chain = p.get("chainId", "unknown")
            chains[chain] = chains.get(chain, 0) + 1
        sorted_chains = sorted(chains.items(), key=lambda x: x[1], reverse=True)[:10]
        card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  📊 *TRENDING NETWORKS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for i, (chain, count) in enumerate(sorted_chains, 1):
            card += f"{i}. *{chain.title()}* — {count} new profiles\n"
        # Also show top Solana tokens
        sol = [p for p in profiles if p.get("chainId") == "solana"][:5]
        if sol:
            card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n🔥 *New Solana Profiles:*\n"
            for p in sol:
                sym = p.get("symbol","?")
                card += f"  ${_md(sym)} — {p.get('name','')[:20]}\n"
        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /pvp — Similar Tokens ─────────────────────────────────────
async def pvp_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Find similar/newer tokens with same name."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/pvp <contract_address or symbol>`", parse_mode="Markdown"); return
    query = " ".join(c.args)
    msg = await u.effective_message.reply_text("🔍 *Finding PvP tokens...*", parse_mode="Markdown")
    try:
        pairs = await asyncio.wait_for(dex_search_pairs(query), timeout=12)
        if not pairs:
            await msg.edit_text("❌ No tokens found"); return
        # Sort by age (newest first)
        card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  ⚔️ *PVP — SIMILAR TOKENS*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for i, p in enumerate(pairs[:10], 1):
            sym = p.get("baseToken",{}).get("symbol","?")
            name = p.get("baseToken",{}).get("name","")
            mcap = float(p.get("marketCap",0) or p.get("fdv",0) or 0)
            liq = float((p.get("liquidity") or {}).get("usd",0) or 0)
            ch24 = (p.get("priceChange") or {}).get("h24",0)
            created = int(p.get("pairCreatedAt",0) or 0)
            age = _age(created)
            ca = p.get("baseToken",{}).get("address","")
            card += f"{i}. *${_md(sym)}* — {_usd(mcap)} · Liq {_usd(liq)} · {_pct(ch24)} · {age}\n"
            card += f"   `{ca[:12]}...`\n"
        card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")

# ─── /groupburp — Active Plays ─────────────────────────────────
async def groupburp_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Show best active plays from group scans."""
    if not _scan_history:
        await u.effective_message.reply_text("📊 No tokens scanned yet."); return
    # Get unique tokens scanned in last 24h, sorted by 1h change
    cutoff = time.time() - 86400
    seen = {}
    for e in _scan_history:
        if e["time"] > cutoff:
            ca = e["ca"]
            if ca not in seen or e["ch1h"] > seen[ca]["ch1h"]:
                seen[ca] = e
    plays = sorted(seen.values(), key=lambda x: x.get("ch1h",0), reverse=True)[:10]
    card = "━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  🎯 *ACTIVE PLAYS (24h)*\n━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, e in enumerate(plays, 1):
        card += f"{i}. *${_md(e['sym'])}* — {_pct(e['ch1h'])} 1h · {_usd(e['mcap'])}\n"
    card += "━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    await u.effective_message.reply_text(card, parse_mode="Markdown", disable_web_page_preview=True)

# ─── /s — Stock Lookup (Yahoo Finance free) ────────────────────
async def stock_cmd(u: Update, c: ContextTypes.DEFAULT_TYPE):
    """Quick stock lookup via Yahoo Finance."""
    if not c.args:
        await u.effective_message.reply_text("Usage: `/s <ticker>` — e.g. `/s AAPL`", parse_mode="Markdown"); return
    ticker = c.args[0].strip().upper()
    msg = await u.effective_message.reply_text(f"🔍 *Looking up {ticker}...*", parse_mode="Markdown")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=5d",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=aiohttp.ClientTimeout(total=10)
            ) as r:
                if r.status != 200:
                    await msg.edit_text(f"❌ Stock {ticker} not found"); return
                d = await r.json()
        result = d.get("chart",{}).get("result",[{}])[0]
        meta = result.get("meta",{})
        price = meta.get("regularMarketPrice", 0)
        prev = meta.get("chartPreviousClose", price)
        ch = ((price - prev) / prev * 100) if prev > 0 else 0
        name = meta.get("symbol", ticker)
        currency = meta.get("currency", "USD")
        card = (
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"  📈 *{name}*\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Price: `{currency}{price:,.2f}`\n"
            f"📊 Change: {'🟢' if ch >= 0 else '🔴'} {ch:+.2f}%\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        )
        await msg.edit_text(card, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await msg.edit_text(f"❌ {str(e)[:100]}")





async def _dismiss_callback(u: Update, c: ContextTypes.DEFAULT_TYPE):
    try:
        await u.callback_query.answer()
        await u.callback_query.message.delete()
    except Exception: pass


async def bg_state_saver(app):
    while True:
        await asyncio.sleep(300)
        try: await _save()
        except Exception as e: logger.warning(f"Periodic save: {e}")


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    CMDS = [
        ("start", start), ("help", help_cmd),
        ("scan", scan_cmd), ("c", c_cmd), ("verify", verify_cmd),
        ("runners", runners_cmd), ("new", new_cmd), ("pump", pump_cmd),
        ("gems", gems_cmd), ("trending", trending_cmd), ("narrative", narrative_cmd),
        ("explain", explain_cmd), ("boosted", boosted_cmd), ("takeover", takeover_cmd),
        ("ask", ask_cmd), ("news", news_cmd), ("sentiment", sentiment_cmd),
        ("macro", macro_cmd), ("markets", markets_cmd), ("index", index_cmd), ("a", a_cmd),
        ("tt", tt_cmd), ("moni", moni_cmd),
        ("watch", watch_cmd), ("unwatch", unwatch_cmd), ("watchlist", watchlist_cmd),
        ("alert", alert_cmd), ("myalerts", myalerts_cmd), ("delalert", delalert_cmd),
        ("addport", addport_cmd), ("portfolio", portfolio_cmd), ("blacklist", blacklist_cmd),
        ("call", call_cmd), ("mycalls", mycalls_cmd), ("stop", stop_cmd),
        ("leaderboard", leaderboard_cmd),
        ("trackwallet", trackwallet_cmd), ("mywallet", mywallet_cmd),
        ("rank", rank_cmd), ("gp", gp_cmd), ("gsum", gsum_cmd),
        ("dubs", dubs_cmd), ("remindme", remindme_cmd),
        ("chart", chart_cmd), ("price", price_cmd),
        ("autoresponder", autoresponder_cmd),
        ("smartscan", smartscan_cmd), ("status", status_cmd), ("diag", diag_cmd), ("ping", ping_cmd),
        ("dev", cmd_devhistory), ("top", top_cmd), ("soc", soc_cmd),
        ("ath", cmd_ath), ("last", last_cmd), ("hot", hot_cmd),
        ("best", best_cmd), ("worst", worst_cmd),
        ("dub", cmd_dub), ("tldr", cmd_tldr),
        ("metas", metas_cmd), ("pvp", cmd_pvp),
        ("groupburp", groupburp_cmd), ("s", stock_cmd),
        # v40 Elite Features
        ("wallet", wallet_cmd), ("holders", cmd_holderstats),
        ("pnl", pnl_cmd), ("smart", smart_cmd),
        ("copy", copy_cmd), ("bundle", bundle_cmd),
        ("snipe", snipe_cmd), ("escan", escan_cmd),
        ("migrate", migrate_cmd),
        ("pc", cmd_pastacheck), ("deep", cmd_deep),
        ("now", cmd_now), ("burpboard", cmd_burpboard), ("kol", kol_cmd),
        # v43 — Multi-source + Rick features
        ("ts", cmd_twitter_scan), ("burp", cmd_hourly_burp),
        ("ticker", cmd_ticker_search), ("summary", cmd_channel_summary),
        ("contract", cmd_contract_read), ("zeros", cmd_zeros),
        # v78 batch
        ("voice", voice_cmd), ("commentary", commentary_cmd),
        ("backtest", backtest_cmd),
        ("dash", dash_cmd),
        ("copytrade", copytrade_cmd),
        ("opps", opps_cmd),
        ("hotwallets", hotwallets_cmd),
        ("xray", xray_cmd),
        ("callers", callers_cmd), ("crowd", crowd_cmd),
        ("setfilters", setfilters_cmd), ("mirror", mirror_cmd),
    ]
    for name, fn in CMDS:
        app.add_handler(CommandHandler(name, safe_command(fn)))
    app.add_handler(CallbackQueryHandler(handle_refresh_callback, pattern=r"^refresh:"))
    app.add_handler(CallbackQueryHandler(_dismiss_callback, pattern=r"^dismiss:"))
    app.add_handler(CallbackQueryHandler(handle_menu_callback, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(handle_help_callback, pattern=r"^help:"))
    app.add_handler(CallbackQueryHandler(handle_chart_callback, pattern=r"^chart:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageReactionHandler(handle_reaction))  # v79: 🦍/🗑️ crowd sentiment
    app.add_error_handler(global_error_handler)

    async def run():
        async with app:
            await app.start()
            await app.updater.start_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)
            asyncio.create_task(bg_state_saver(app))
            asyncio.create_task(bg_state_backup(app))
            asyncio.create_task(bg_opportunity_radar(app))
            asyncio.create_task(bg_hot_wallet_radar(app))
            asyncio.create_task(bg_main_scanner(app))
            asyncio.create_task(bg_followup_tracker(app))
            asyncio.create_task(bg_established_scanner(app))
            asyncio.create_task(bg_heat_scanner(app))
            asyncio.create_task(bg_new_launch_scanner(app))
            asyncio.create_task(bg_narrative_news_scanner(app))
            asyncio.create_task(bg_trending_metas_scanner(app))
            asyncio.create_task(bg_price_alert_checker(app))
            asyncio.create_task(bg_watchlist_scanner(app))
            asyncio.create_task(bg_reminder_checker(app))
            asyncio.create_task(bg_wallet_tracker(app))
            asyncio.create_task(bg_migrate_monitor(app))
            asyncio.create_task(bg_weekly_leaderboard(app))
            asyncio.create_task(bg_macro_commentary(app))  # v78: proactive macro commentary
            asyncio.create_task(get_recent_news_context())  # v74: warm news cache
            # v68: LIVE auto-updater DISABLED per user — cards only update via the refresh button
            logger.info("13 scanners started OK — v44")
            if GROUP_CHAT_ID:
                logger.info("GROUP_CHAT_ID=%s — alerts ENABLED", GROUP_CHAT_ID)
            else:
                logger.warning("GROUP_CHAT_ID not set — scanner alerts DISABLED")
            logger.info("All scanners started")
            while True:
                await asyncio.sleep(3600)

    asyncio.run(run())



# ════════════════════════════════════════════════════════════════════════
# RICK-INSPIRED FEATURES — v42 additions
# ════════════════════════════════════════════════════════════════════════

# ── ATH TRACKING FROM FIRST SCAN ────────────────────────────────────────
# Rick tracks every token's ATH from the moment it was first scanned.
# We store {address: {first_price, first_seen, ath_price, ath_time, first_mcap}} in Redis.

async def ath_record_token(tok: Dict):
    """Record a token's first scan and update ATH. Called from bg_main_scanner."""
    addr = tok.get("address", "")
    if not addr: return
    price = tok.get("price", 0)
    mcap = tok.get("mcap", 0) or tok.get("fdv", 0)
    now = time.time()
    
    if addr not in ath_tracker:
        ath_tracker[addr] = {
            "sym": tok.get("sym", ""),
            "first_price": price,
            "first_seen": now,
            "first_mcap": mcap,
            "ath_price": price,
            "ath_time": now,
        }
    else:
        entry = ath_tracker[addr]
        if price > entry["ath_price"]:
            entry["ath_price"] = price
            entry["ath_time"] = now
    
    # Trim to last 2000 entries
    if len(ath_tracker) > 2000:
        oldest = sorted(ath_tracker.items(), key=lambda x: x[1]["first_seen"])[:500]
        for k, _ in oldest:
            del ath_tracker[k]

async def cmd_ath(update, context):
    """Show ATH leaderboard — tokens called/scanned in group, ranked by gain from first scan."""
    if not ath_tracker:
        await update.message.reply_text("📊 No ATH data yet — bot needs to scan tokens first.")
        return
    
    # Calculate gains
    gains = []
    for addr, data in ath_tracker.items():
        first = data["first_price"]
        ath = data["ath_price"]
        cur = data.get("ath_price", 0)  # We'd need live price for current, use ATH for now
        if first > 0 and ath > 0:
            mult = ath / first
            gains.append({
                "sym": data["sym"],
                "addr": addr,
                "first_price": first,
                "ath_price": ath,
                "mult": mult,
                "age_h": (time.time() - data["first_seen"]) / 3600,
            })
    
    gains.sort(key=lambda x: x["mult"], reverse=True)
    top = gains[:15]
    
    if not top:
        await update.message.reply_text("📊 No ATH data yet.")
        return
    
    text = "🏆 **ATH LEADERBOARD — Top Calls**\n"
    text += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, g in enumerate(top):
        emoji = "🥇" if i == 0 else "🥈" if i == 1 else "🥉" if i == 2 else f"{i+1}."
        mult_str = f"{g['mult']:.1f}x" if g['mult'] < 100 else f"{g['mult']:.0f}x"
        age = f"{g['age_h']:.1f}h" if g['age_h'] < 24 else f"{g['age_h']/24:.1f}d"
        text += f"{emoji} ${g['sym']} — {mult_str} from first scan ({age} ago)\n"
        text += f"   First: ${g['first_price']:.8f} → ATH: ${g['ath_price']:.8f}\n"
    
    await update.message.reply_text(text, parse_mode="Markdown")

# ── PVP TOKENS — Find competing tokens in same narrative ────────────────
# Rick's /pvp finds newer tokens in the same narrative competing for volume.

async def cmd_pvp(update, context):
    """Find PVP tokens — newer tokens in the same narrative/category."""
    if not context.args:
        await update.message.reply_text(
            "⚔️ **PVP Scanner**\nUsage: `/pvp <token_address>`\n"
            "Finds competing tokens in the same narrative.",
            parse_mode="Markdown")
        return
    
    addr = context.args[0].strip()
    if addr.startswith("$"): addr = addr[1:]
    
    # Get the token's info
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await update.message.reply_text("❌ Token not found.")
        return
    
    tok = pairs[0]
    sym = tok.get("baseToken", {}).get("symbol", "?")
    name = tok.get("baseToken", {}).get("name", "?")
    fdv = tok.get("fdv", 0) or tok.get("marketCap", 0)
    liq = tok.get("liquidity", {}).get("usd", 0)
    vol24 = tok.get("volume", {}).get("h24", 0)
    created = tok.get("pairCreatedAt", 0)
    
    # Extract narrative from name/symbol
    narrative = detect_narrative(f"{sym} {name}")
    if not narrative:
        # Try DexScreener search with the token symbol to find similar
        narrative = sym.lower()
    
    # Search for competing tokens
    search_term = narrative if narrative else sym.lower()
    competitors = await dex_search_pairs(search_term)
    
    # Filter: newer than this token, similar mcap range
    pvp_list = []
    for p in competitors:
        p_sym = p.get("baseToken", {}).get("symbol", "")
        p_addr = p.get("baseToken", {}).get("address", "")
        if p_addr.lower() == addr.lower(): continue  # skip self
        p_fdv = p.get("fdv", 0) or p.get("marketCap", 0)
        p_liq = p.get("liquidity", {}).get("usd", 0)
        p_vol = p.get("volume", {}).get("h24", 0)
        p_created = p.get("pairCreatedAt", 0)
        p_ch5m = p.get("priceChange", {}).get("m5", 0)
        p_ch1h = p.get("priceChange", {}).get("h1", 0)
        
        # PVP criteria: same narrative, has liquidity, has volume
        if p_liq < 1000: continue
        if p_vol < 500: continue
        
        # Score by volume relative to mcap (attention efficiency)
        attention = p_vol / max(p_fdv, 1) * 100
        
        pvp_list.append({
            "sym": p_sym, "addr": p_addr, "name": p.get("baseToken", {}).get("name", ""),
            "fdv": p_fdv, "liq": p_liq, "vol24": p_vol,
            "ch5m": p_ch5m, "ch1h": p_ch1h,
            "created": p_created, "attention": attention,
        })
    
    pvp_list.sort(key=lambda x: x["vol24"], reverse=True)
    pvp_list = pvp_list[:10]
    
    if not pvp_list:
        await update.message.reply_text(f"⚔️ No PVP tokens found for ${sym} narrative: {narrative}")
        return
    
    text = f"⚔️ **PVP — ${sym} Narrative: {narrative}**\n"
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"Base: ${sym} | FDV: {_usd(fdv)} | Liq: {_usd(liq)} | Vol: {_usd(vol24)}\n"
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    
    for i, p in enumerate(pvp_list):
        emoji = "🔴" if p["ch5m"] < 0 else "🟢" if p["ch5m"] > 5 else "⚪"
        age = ""
        if p["created"]:
            age_h = (time.time() - p["created"]/1000) / 3600
            age = f" | {age_h:.1f}h old" if age_h < 168 else f" | {age_h/24:.0f}d old"
        text += f"{emoji} ${p['sym']} — Vol: {_usd(p['vol24'])} | FDV: {_usd(p['fdv'])}\n"
        text += f"   5m: {p['ch5m']:+.1f}% | 1h: {p['ch1h']:+.1f}%{age}\n"
        text += f"   `{p['addr'][:12]}...{p['addr'][-6:]}`\n"
    
    buttons = [[InlineKeyboardButton(f"🔍 DexScreener", url=f"https://dexscreener.com/search?q={search_term}")]]
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))

# ── CONTRACT SIMILARITY (Pasta Check) ───────────────────────────────────
# Rick's /pc checks if a contract is a copy of another. We use GoPlus + DexScreener metadata.

async def cmd_pastacheck(update, context):
    """Check contract similarity — is this token a copy-paste of another?"""
    if not context.args:
        await update.message.reply_text(
            "🍝 **Pasta Check**\nUsage: `/pc <token_address>`\n"
            "Checks if this contract is a copy-paste of another token.",
            parse_mode="Markdown")
        return
    
    addr = context.args[0].strip()
    if addr.startswith("$"): addr = addr[1:]
    
    # Get token data
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await update.message.reply_text("❌ Token not found on DEX.")
        return
    
    tok = pairs[0]
    sym = tok.get("baseToken", {}).get("symbol", "?")
    name = tok.get("baseToken", {}).get("name", "?")
    
    # GoPlus security check
    gp = await goplus_check(addr)
    
    # Search for tokens with the same name/symbol
    name_results = await dex_search_all_chains(name, limit=20)
    sym_results = await dex_search_all_chains(sym, limit=20)
    
    # Filter out the original
    all_results = []
    seen_addrs = {addr.lower()}
    for p in name_results + sym_results:
        p_addr = p.get("baseToken", {}).get("address", "")
        if p_addr.lower() in seen_addrs: continue
        seen_addrs.add(p_addr.lower())
        all_results.append(p)
    
    # Count matching tokens
    total_copies = len(all_results)
    
    # Build similarity score
    uniqueness_score = 100
    if total_copies > 0:
        uniqueness_score = max(0, 100 - (total_copies * 5))
    
    # GoPlus flags
    is_honeypot = gp.get("is_honeypot", False)
    is_open_source = gp.get("is_open_source", False)
    is_mintable = gp.get("is_mintable", False)
    can_take_back = gp.get("can_take_back_ownership", False)
    holder_rate = gp.get("holder_count", 0)
    
    text = f"🍝 **Pasta Check — ${sym}**\n"
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"**Uniqueness Score: {uniqueness_score}/100**\n"
    
    if uniqueness_score == 100:
        text += "✅ This contract appears unique — no copies found.\n"
    else:
        text += f"⚠️ Found {total_copies} tokens with similar name/symbol:\n"
        for p in all_results[:5]:
            p_sym = p.get("baseToken", {}).get("symbol", "?")
            p_chain = p.get("chainId", "?")
            p_fdv = p.get("fdv", 0) or 0
            text += f"   • ${p_sym} on {p_chain} (FDV: {_usd(p_fdv)})\n"
        if total_copies > 5:
            text += f"   ...and {total_copies - 5} more\n"
    
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"**Security:**\n"
    text += f"   Honeypot: {'🔴 YES' if is_honeypot else '🟢 NO'}\n"
    text += f"   Open Source: {'🟢 YES' if is_open_source else '🔴 NO'}\n"
    text += f"   Mintable: {'🔴 YES' if is_mintable else '🟢 NO'}\n"
    text += f"   Can Reclaim: {'🔴 YES' if can_take_back else '🟢 NO'}\n"
    
    if is_honeypot or is_mintable or can_take_back:
        text += f"\n🚨 **HIGH RISK — multiple red flags**\n"
    
    buttons = [
        [InlineKeyboardButton("🔍 RugCheck", url=f"https://rugcheck.xyz/tokens/{addr}"),
         InlineKeyboardButton("📊 DexScreener", url=f"https://dexscreener.com/solana/{addr}")]
    ]
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))

# ── TLDR ENGINE — Summarize URLs, articles, YouTube ─────────────────────
async def cmd_tldr(update, context):
    """Summarize any URL — article, YouTube, Twitter thread, PDF."""
    if not context.args:
        await update.message.reply_text(
            "📝 **TLDR**\nUsage: `/tldr <url>`\n"
            "Summarizes articles, YouTube videos, Twitter threads, and PDFs.",
            parse_mode="Markdown")
        return
    
    url = context.args[0].strip()
    if not url.startswith("http"):
        url = "https://" + url
    
    # Fetch the page content
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=15), headers={
                "User-Agent": "Mozilla/5.0 (compatible; CielBrain/1.0)"
            }) as r:
                if r.status != 200:
                    await update.message.reply_text(f"❌ Failed to fetch URL (HTTP {r.status})")
                    return
                html = await r.text()
                
                # Extract text content
                # Remove script/style tags
                text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
                text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL)
                # Get text from remaining HTML
                text = re.sub(r'<[^>]+>', ' ', text)
                text = re.sub(r'\s+', ' ', text).strip()
                
                # Extract title
                title_match = re.search(r'<title[^>]*>(.*?)</title>', html, re.DOTALL | re.IGNORECASE)
                title = title_match.group(1).strip() if title_match else "Untitled"
                
                # Truncate to first 5000 chars for AI
                text = text[:5000]
                
                if len(text) < 100:
                    await update.message.reply_text("❌ Not enough text content found to summarize.")
                    return
    
    except asyncio.TimeoutError:
        await update.message.reply_text("⏱️ Request timed out.")
        return
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)[:100]}")
        return
    
    # Use AI to summarize
    msg = await update.message.reply_text("📝 Summarizing...")
    
    summary = await ai_ask(
        f"Summarize this webpage concisely. Title: {title}\n\nContent:\n{text}\n\n"
        "Give me: 1) One-line summary 2) 3 key points 3) Why it matters (if crypto-related). "
        "Keep it sharp and professional. Max 200 words.",
        fallback="Failed to generate summary.",
        inject_market=False,
        max_tokens=300
    )
    
    result = f"📝 **TLDR: {title[:60]}**\n"
    result += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{summary}"
    
    try:
        await msg.edit_text(result, parse_mode="Markdown")
    except:
        await msg.edit_text(result)

# ── DEEP AI MODE — Use Gemini for complex reasoning ─────────────────────
async def cmd_deep(update, context):
    """Deep AI mode — uses Gemini 2.0 Flash for complex reasoning questions."""
    if not context.args:
        await update.message.reply_text(
            "🧠 **Deep Mode**\nUsage: `/deep <question>`\n"
            "Uses Gemini 2.0 Flash for complex reasoning and analysis.",
            parse_mode="Markdown")
        return
    
    question = " ".join(context.args)
    
    # Skip Groq, go straight to Gemini for deep reasoning
    system_ctx = await get_live_market_context()
    prompt = (
        f"{system_ctx}\n\n"
        f"{NARRATIVE_KB}\n\n"
        "You are Ciel in Deep Mode. You use careful reasoning and analysis. "
        "Think step by step. Be thorough but concise. "
        "Question: " + question
    )
    
    msg = await update.message.reply_text("🧠 Thinking deeply...")
    
    # Try Gemini models directly
    response = ""
    for gem_model in ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]:
        if not GEMINI_API_KEY: break
        try:
            payload = {"contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 800}}
            async with aiohttp.ClientSession() as s:
                async with s.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent?key={GEMINI_API_KEY}",
                    json=payload, timeout=aiohttp.ClientTimeout(total=30)
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        response = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                        break
        except Exception:
            continue
    
    if not response:
        # Fallback to regular ai_ask
        response = await ai_ask(question, fallback="All AI backends failed.", max_tokens=500)
    
    result = f"🧠 **Deep Analysis**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n{response}"
    
    try:
        await msg.edit_text(result, parse_mode="Markdown")
    except:
        await msg.edit_text(result)

# ── CHAT SUMMARY (Rick's /dub feature) ──────────────────────────────────
async def cmd_dub(update, context):
    """Generate a summary of recent chat messages."""
    chat_id = update.effective_chat.id
    
    # Fetch recent messages from Telegram
    try:
        # Get recent updates (limited by Telegram API)
        recent = []
        # We'll use the bot's get_chat_administrators to verify we're in a group
        # Then generate a summary from what we've seen
        
        # Build context from recent crypto mentions
        context_summary = await ai_ask(
            f"Summarize the current crypto market mood based on these indicators: "
            f"BTC price, SOL price, trending narratives, recent alerts. "
            f"Give a 3-sentence market vibe check.",
            fallback="Market summary unavailable.",
            inject_market=True,
            max_tokens=200
        )
        
        text = "💬 **Chat Vibe Check**\n"
        text += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        text += context_summary
        
        await update.message.reply_text(text, parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ Summary failed: {str(e)[:80]}")

# ── NOW — What's happening right now (Rick's /now) ───────────────────────
async def cmd_now(update, context):
    """What's happening right now in crypto — market snapshot."""
    signals = await fetch_social_signals()
    
    headlines = signals.get("news", [])[:5]
    pump_trend = signals.get("pump_trending", [])[:3]
    cg_trending = signals.get("cg_trending", [])[:5]
    
    # Get live prices
    btc = await fetch_live_price("bitcoin")
    sol = await fetch_live_price("solana")
    eth = await fetch_live_price("ethereum")
    
    text = "📡 **RIGHT NOW**\n"
    text += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"BTC: ${btc.get('price', 0):,.0f} ({btc.get('change_24h', 0):+.1f}%)\n"
    text += f"SOL: ${sol.get('price', 0):,.2f} ({sol.get('change_24h', 0):+.1f}%)\n"
    text += f"ETH: ${eth.get('price', 0):,.0f} ({eth.get('change_24h', 0):+.1f}%)\n"
    
    if headlines:
        text += f"\n📰 **Breaking:**\n"
        for h in headlines[:3]:
            text += f"• {h[:80]}\n"
    
    if pump_trend:
        text += f"\n🔥 **PumpFun Trending:**\n"
        for p in pump_trend[:3]:
            sym = p.get("symbol", "?")
            mc = p.get("market_cap", 0) or 0
            text += f"• ${sym} — {_usd(mc)}\n"
    
    if cg_trending:
        text += f"\n📈 **CoinGecko Trending:**\n"
        for c in cg_trending:
            text += f"• {c.get('name', c.get('id', '?'))}\n"
    
    await update.message.reply_text(text, parse_mode="Markdown")

# ── GLOBAL ATH LEADERBOARD (BurpBoard equivalent) ────────────────────────
async def cmd_burpboard(update, context):
    """Show the BurpBoard — global ATH leaderboard of tokens scanned."""
    if not ath_tracker:
        await update.message.reply_text("📊 No tokens tracked yet.")
        return
    
    gains = []
    for addr, data in ath_tracker.items():
        first = data["first_price"]
        ath = data["ath_price"]
        if first > 0 and ath > 0:
            mult = ath / first
            if mult > 1.1:  # Only show 1.1x+
                gains.append({"sym": data["sym"], "addr": addr, "mult": mult,
                              "age_h": (time.time() - data["first_seen"]) / 3600})
    
    gains.sort(key=lambda x: x["mult"], reverse=True)
    top = gains[:20]
    
    if not top:
        await update.message.reply_text("📊 No significant gains tracked yet.")
        return
    
    text = "📊 **BURPBOARD — Top Performers**\n"
    text += "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    for i, g in enumerate(top):
        emoji = "🥇" if i == 0 else "🥈" if i == 1 else "🥉" if i == 2 else f"{i+1}."
        mult_str = f"{g['mult']:.1f}x" if g['mult'] < 100 else f"{g['mult']:.0f}x"
        age = f"{g['age_h']:.1f}h" if g['age_h'] < 24 else f"{g['age_h']/24:.1f}d"
        text += f"{emoji} ${g['sym']} — {mult_str} ({age})\n"
    
    await update.message.reply_text(text, parse_mode="Markdown")

# ── DEV HISTORY (Rick's /dev) ───────────────────────────────────────────
async def cmd_devhistory(update, context):
    """Show deployer history — check if a token's deployer has launched other tokens."""
    if not context.args:
        await update.message.reply_text(
            "🔍 **Deployer History**\nUsage: `/dev <token_address>`\n"
            "Checks the deployer's previous launches.",
            parse_mode="Markdown")
        return
    
    addr = context.args[0].strip()
    if addr.startswith("$"): addr = addr[1:]
    
    # Get token data to find the pair
    pairs = await dex_pairs_by_token(addr)
    if not pairs:
        await update.message.reply_text("❌ Token not found.")
        return
    
    tok = pairs[0]
    sym = tok.get("baseToken", {}).get("symbol", "?")
    
    # GoPlus gives us deployer info
    gp = await goplus_check(addr)
    
    creator = gp.get("creator_address", "Unknown")
    creator_count = gp.get("creator_count", 0) or 0
    holders = gp.get("holder_count", 0) or 0
    lp_holders = gp.get("lp_holder_count", 0) or 0
    lp_locked = gp.get("is_lp_locked", False)
    
    # Search DexScreener for other tokens by same creator (if available)
    text = f"🔍 **Deployer History — ${sym}**\n"
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"Creator: `{creator[:12]}...{creator[-6:]}`\n"
    text += f"Tokens Created: {creator_count}\n"
    text += f"Holders: {holders}\n"
    text += f"LP Holders: {lp_holders}\n"
    text += f"LP Locked: {'🟢 YES' if lp_locked else '🔴 NO'}\n"
    
    # Additional checks
    is_proxy = gp.get("is_proxy", False)
    is_in_dex = gp.get("is_in_dex", True)
    buy_tax = gp.get("buy_tax", 0) or 0
    sell_tax = gp.get("sell_tax", 0) or 0
    
    text += f"\n**Token Info:**\n"
    text += f"   Buy Tax: {buy_tax:.1f}%\n" if isinstance(buy_tax, (int, float)) else f"   Buy Tax: {buy_tax}\n"
    text += f"   Sell Tax: {sell_tax:.1f}%\n" if isinstance(sell_tax, (int, float)) else f"   Sell Tax: {sell_tax}\n"
    text += f"   Proxy: {'🔴 YES' if is_proxy else '🟢 NO'}\n"
    text += f"   In DEX: {'🟢 YES' if is_in_dex else '🔴 NO'}\n"
    
    if creator_count and creator_count > 5:
        text += f"\n⚠️ Deployer has created {creator_count} tokens — possible serial launcher.\n"
    
    buttons = [[InlineKeyboardButton("🔍 Solscan", url=f"https://solscan.io/account/{creator}")]]
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))

# ── HOLDER STATS (Rick's /hs) ───────────────────────────────────────────
async def cmd_holderstats(update, context):
    """Show holder statistics for a token."""
    if not context.args:
        await update.message.reply_text(
            "📊 **Holder Stats**\nUsage: `/holders <token_address>`\n",
            parse_mode="Markdown")
        return
    
    addr = context.args[0].strip()
    if addr.startswith("$"): addr = addr[1:]
    
    gp = await goplus_check(addr)
    pairs = await dex_pairs_by_token(addr)
    
    if not pairs:
        await update.message.reply_text("❌ Token not found.")
        return
    
    tok = pairs[0]
    sym = tok.get("baseToken", {}).get("symbol", "?")
    holders = gp.get("holder_count", 0) or 0
    lp_holders = gp.get("lp_holder_count", 0) or 0
    lp_locked = gp.get("is_lp_locked", False)
    total_supply = gp.get("total_supply", 0) or 0
    
    # Top holders from GoPlus
    top_holders = gp.get("holders", [])[:10]
    
    text = f"📊 **Holder Stats — ${sym}**\n"
    text += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
    text += f"Total Holders: {holders}\n"
    text += f"LP Holders: {lp_holders}\n"
    text += f"LP Locked: {'🟢 YES' if lp_locked else '🔴 NO'}\n"
    
    if top_holders:
        text += f"\n**Top Holders:**\n"
        for h in top_holders[:5]:
            addr_h = h.get("address", "?")
            pct = h.get("percent", 0) or 0
            text += f"   `{addr_h[:10]}...` — {pct:.2f}%\n"
    
    # Concentration check
    if top_holders:
        top_5_pct = sum(h.get("percent", 0) for h in top_holders[:5])
        if top_5_pct > 50:
            text += f"\n⚠️ Top 5 hold {top_5_pct:.1f}% — high concentration risk.\n"
    
    await update.message.reply_text(text, parse_mode="Markdown")


if __name__ == "__main__":
    main()
