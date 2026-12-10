"""End-to-end smoke test: the REAL built UI in Qt's offscreen WebEngine (no window is shown) talking to the REAL
dispatcher (fake key store / fake provider). Usage: e2e_check.py SCENARIO ; prints one JSON line."""
import json
import re
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path

import PySide6.QtWidgets  # noqa: F401
import webshell as shell

shell.register_scheme()
from PySide6.QtCore import QTimer
from PySide6.QtWebEngineCore import QWebEngineScript
from PySide6.QtWidgets import QApplication

from core.api import build_dispatcher
from core.bridge import Bridge
from core.db import Database

SCEN = sys.argv[1]
ROOT = Path(__file__).resolve().parent.parent


class Sec:
    backend_name = "fake"
    def __init__(self): self.d = {}
    def get(self, n): return self.d.get(n)
    def has(self, n): return bool(self.d.get(n))
    def set(self, n, v): self.d[n] = v
    def delete(self, n): self.d.pop(n, None)


MODELS = [{"id": i, "free": False} for i in ("whisper-large-v3", "llama-3.3-70b-versatile", "openai/gpt-oss-120b", "playai-tts")]
app = QApplication([])
DOCKER = None
if SCEN == "tour":   # canned, real-shaped Docker data so the container/image rows are really drawn
    sys.path.insert(0, str(Path(__file__).parent))
    import test_docker_ctl as T
    from core.docker_ctl import DockerCtl
    DOCKER = DockerCtl(run=T.Fake({"ps": T.jl(T.PS_RUNNING, T.PS_STOPPED, T.PS_PLAIN), "images": T.jl(T.IMAGE, T.DANGLING), "system df": T.jl(*T.DF),
                                   "stats": T.jl(T.STATS), "logs": "line one\nline two\n"}), find=lambda: "/usr/bin/docker")
DB = Database(":memory:")
if SCEN != "welcome":                 # every other scenario is a person who has already set NOVA up
    build_dispatcher(DB, secrets=Sec()).call("profile.setup", {"name": "Tester", "lock": SCEN == "locked"})
api = build_dispatcher(DB, secrets=Sec(), ai_deps={"lister": lambda base, key: MODELS}, docker=DOCKER, authenticate=lambda pw: "" if pw else "Enter")   # a new start
assert api.call("ai.setKey", {"provider": "groq", "key": "gsk_test"})["ok"]
if SCEN == "old-engine":      # the engine from BEFORE an update: no version field, ai.models returns bare names
    api.register("app.ping", lambda p: {"pong": True})
    api.register("ai.models", lambda p: ["llama-3.3-70b-versatile", "whisper-large-v3"])
if SCEN == "tour":
    api.register("music.state", lambda p: {"online": False})          # do not depend on a player running on this machine
    api.call("notes.create", {"title": "Weekly plan", "body": "# Plan\n\n- [ ] call Priya\n\nplain **bold word** end"})
    api.call("projects.save", {"name": "demo", "folder": str(ROOT), "terminalCmds": ["ls"], "ports": [3000]})
if SCEN == "bad-data":        # an engine answering with garbage: the page must show a readable error, not a blank screen
    api.register("docker.overview", lambda p: {"status": "ok", "message": "x", "containers": "oops", "images": None, "usage": 5})

w = shell.MainWindow(Bridge(api), ROOT / "web" / "out")
w.resize(1280, 900)
w.show()
page = w._page
cap = QWebEngineScript()
cap.setName("capture"); cap.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
cap.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
cap.setSourceCode("window.__errs=[];window.addEventListener('error',e=>__errs.push(String(e.message)));")
page.scripts().insert(cap)

out = {"scenario": SCEN}
CLICK = "(function(sel,re){var b=[...document.querySelectorAll(sel)].find(x=>re.test(x.textContent.trim()));if(b){b.click();return true}return false})"
STEPS = [  # (js, wait-until predicate on the page text, label)
    ("true", lambda t: "Everything local" in t or "Home" in t and "NOVA" in t, "loaded"),
]
TYPE = """(function(){var i=document.querySelector('input[placeholder="Your name"]');
Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(i,'Tester');i.dispatchEvent(new Event('input',{bubbles:true}))})()"""
if SCEN == "welcome":
    STEPS = [("true", lambda t: "What should I call you?" in t and "Workflows" not in t, "welcome-shown"),
             ("""document.body.insertAdjacentHTML('beforeend','<div>GL:'+[...document.querySelectorAll('.elemental-panel')].map(p=>p.querySelector('canvas').style.display==='none'?'x':'ok').join(',')+'</div>')""",
              lambda t: "GL:" in t, "backdrop-checked"),
             (TYPE, lambda t: True, "name-typed"),
             (f"{CLICK}('button',/^Continue$/)", lambda t: "Tester" in t and "Workflows" in t, "home-greets-by-name")]
PW = """(function(){var i=document.querySelector('input[type=password]');
Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(i,'pw');i.dispatchEvent(new Event('input',{bubbles:true}))})()"""
if SCEN == "locked":
    STEPS = [("true", lambda t: "TESTER" in t.upper() and "Workflows" not in t, "lock-shown"),
             (PW, lambda t: True, "password-typed"),
             (f"{CLICK}('button',/^Login$/)", lambda t: "Workflows" in t and "LOGIN" not in t.upper(), "unlocked"),
             (f"{CLICK}('button',/Log out$/)", lambda t: "TESTER" in t.upper() and "Workflows" not in t and "Welcome" not in t, "locked-again")]
if SCEN in ("normal", "old-engine"):
    STEPS += [("document.querySelector('a[href=\"/assistant/\"]').click()", lambda t: "Call helper" in t and "Setup" in t, "assistant"),
              (f"{CLICK}('button',/^Setup$/)", lambda t: "Providers & API keys" in t and "key works" in t, "setup"),
              (f"{CLICK}('button',/^See/)", lambda t: "Auto (recommended)" in t or "couldn" in t.lower(), "see-models")]
if SCEN == "tour":
    api.register("music.state", lambda p: {"online": False})          # do not depend on a player running on this machine
    api.call("projects.save", {"name": "demo", "folder": str(ROOT), "terminalCmds": ["ls"], "ports": [3000]})
NOTE_CHK1 = """document.body.insertAdjacentHTML('beforeend','<div>CHK1:'+document.querySelector('.md strong').textContent+'|'+document.querySelectorAll('.md input[type=checkbox]').length+'|'+(document.querySelector('.md').textContent.includes('**')?'RAW':'')+'</div>')"""
NOTE_CHK2 = """document.body.insertAdjacentHTML('beforeend','<div>CHK2:'+getComputedStyle(document.querySelector('.md')).fontFamily.includes('Georgia')+'</div>')"""
NOTE_CHK3 = """document.body.insertAdjacentHTML('beforeend','<div>CHK3:'+document.querySelector('textarea').value.startsWith('- Plan')+'</div>')"""
PICK_CHK = """document.body.insertAdjacentHTML('beforeend','<div>CHK4:'+(document.querySelector('input[placeholder^="Click Browse"]').value.startsWith('/'))+'</div>')"""
UPLOAD = """(async function(){var c=document.createElement('canvas');c.width=c.height=64;var g=c.getContext('2d');g.fillStyle='#c33';g.fillRect(0,0,64,64);
var b=await new Promise(r=>c.toBlob(r,'image/png'));var f=new File([b],'test.png',{type:'image/png'});var dt=new DataTransfer();dt.items.add(f);
var i=document.querySelector('input[type=file]');i.files=dt.files;i.dispatchEvent(new Event('change',{bubbles:true}))})()"""
BG_CHK = """document.body.insertAdjacentHTML('beforeend','<div>CHK5:'+(document.querySelector('.fixed.inset-0 > .bg-cover')||{style:{backgroundImage:''}}).style.backgroundImage.includes('data:image/jpeg')+'</div>')"""
TOUR = [("Home", "/", "Everything local"), ("Notes", "/notes/", "New note"), ("Projects", "/projects/", "demo"),
        ("Docker", "/docker/", "shop-web"), ("Workflows", "/workflows/", "What is a workflow?"), ("Meeting", "/meeting/", "Start meeting"),
        ("Music", "/music/", "No music player is running"), ("Storage", "/storage/", "Largest files"), ("Mail", "/mail/", "Set up Gmail"), ("Workspace", "/workspace/", "Calendar"), ("Assistant", "/assistant/", "What can I do for you?"),
        ("Settings", "/settings/", "Privacy in meetings")]
if SCEN == "tour":
    for name, href, text in TOUR:
        STEPS.append((f"document.querySelector('a[href=\"{href}\"]').click()", (lambda t, text=text: text in t and "hit a problem" not in t), name))
    STEPS += [("document.querySelector('a[href=\"/docker/\"]').click()", lambda t: "shop-web" in t, "docker-again"),
              (f"{CLICK}('button',/^Logs$/)", lambda t: "Logs —" in t and "line one" in t, "docker-logs"),
              (f"{CLICK}('button',/^Close$/)", lambda t: "Logs —" not in t, "logs-closed"),
              (f"{CLICK}('button',/^Details$/)", lambda t: "Environment variables" in t or "Loading" in t or "Started" in t, "docker-details"),
              ("document.querySelector('a[href=\"/workflows/\"]').click()", lambda t: "What is a workflow?" in t, "wf"),
              (f"{CLICK}('button',/Open my work folder/)", lambda t: "what will happen when you press run" in t.lower(), "wf-editor"),
              (f"{CLICK}('button',/Add a step/)", lambda t: "Open a website" in t and "Run a program" in t, "wf-add-step"),
              ("document.querySelector('a[href=\"/notes/\"]').click()", lambda t: "Weekly plan" in t, "notes-again"),
              (f"{CLICK}('button',/Weekly plan/)", lambda t: "Both" in t and "Style" in t, "note-open"),
              (NOTE_CHK1, lambda t: "CHK1:bold word|1|" in t, "note-rendered"),
              (f"{CLICK}('button',/Style/)", lambda t: "How notes look" in t, "style-panel"),
              (f"{CLICK}('button',/^Serif$/)", lambda t: "Serif" in t, "style-serif"),
              (NOTE_CHK2, lambda t: "CHK2:true" in t, "style-applied"),
              (f"document.querySelector('textarea').focus();document.querySelector('textarea').setSelectionRange(0,0);{CLICK}('button',/• List/)",
               lambda t: "How notes look" in t, "toolbar-click"),
              (NOTE_CHK3, lambda t: "CHK3:true" in t, "toolbar-formats"),
              ("document.querySelector('a[href=\"/projects/\"]').click()", lambda t: "demo" in t, "projects-again"),
              (f"{CLICK}('button',/^New project$/)", lambda t: "Browse…" in t, "project-form"),
              (f"{CLICK}('button',/^Browse…$/)", lambda t: "Choose this folder" in t and "Places" in t and "Documents" in t or "Choose this folder" in t, "picker-open"),
              (f"{CLICK}('button',/^Choose this folder$/)", lambda t: "Choose this folder" not in t, "picker-chosen"),
              (PICK_CHK, lambda t: "CHK4:true" in t, "folder-filled"),
              ("document.querySelector('a[href=\"/settings/\"]').click()", lambda t: "Appearance" in t, "settings-appearance"),
              (f"{CLICK}('button',/^Appearance$/)", lambda t: "Add picture" in t, "appearance-tab"),
              (UPLOAD, lambda t: "DARKEN" in t.upper(), "background-uploaded"),
              (BG_CHK, lambda t: "CHK5:true" in t, "background-applied")]
if SCEN == "bad-data":
    STEPS += [("document.querySelector('a[href=\"/docker/\"]').click()", lambda t: "hit a problem" in t or "Docker" in t, "docker")]

state = {"i": 0, "tries": 0}


def finish():
    page.runJavaScript("JSON.stringify({text: document.body.innerText, errs: window.__errs})", 0, lambda r: (
        out.update(final=json.loads(r)), report()))


def report():
    t = out["final"]["text"]
    res = {"scenario": SCEN, "reached": out.get("reached", []), "errs": out["final"]["errs"],
           "crashed_generic": "couldn’t load" in t or "couldn't load" in t, "readable_error": "This page hit a problem" in t,
           "has_restart_button": "Restart NOVA" in t, "banner": "don’t match" in t or "don't match" in t,
           "picker_ok": "Auto (recommended)" in t, "lists_names": "llama-3.3-70b-versatile" in t and "whisper-large-v3" in t,
           "sidebar_still_there": "Storage" in t and "Assistant" in t,
           "gl": (re.search(r"GL:([a-z,]+)", t) or [None, ""])[1],
           "page_text_has_crash": "hit a problem" in t or "couldn’t load" in t}
    print(json.dumps(res))
    app.quit()


def tick():
    if state["i"] >= len(STEPS):
        return finish()
    js, pred, label = STEPS[state["i"]]
    if state["tries"] == 0:
        page.runJavaScript(js)
    state["tries"] += 1
    page.runJavaScript("document.body.innerText", 0, lambda t: advance(pred(t or ""), label))


def advance(ok, label):
    print(f"[e2e] {label}: {'ok' if ok else 'waiting'} (try {state['tries']})", file=sys.stderr, flush=True) if ok or state["tries"] % 10 == 0 else None
    if ok:
        out.setdefault("reached", []).append(label)
        state["i"] += 1
        state["tries"] = 0
        QTimer.singleShot(400, tick)
    elif state["tries"] > 40:
        finish()               # report whatever the page shows
    else:
        QTimer.singleShot(300, lambda: page.runJavaScript("document.body.innerText", 0, lambda t: advance(STEPS[state["i"]][1](t or ""), label)))


QTimer.singleShot(2500, tick)
QTimer.singleShot(100000, finish)   # never exit silently: report how far we got
app.exec()
