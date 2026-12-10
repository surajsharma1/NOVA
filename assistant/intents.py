"""Turn a spoken sentence into an Intent. Rule-based on purpose: it runs offline in microseconds, is deterministic and
is easy to test for accuracy. Anything it cannot place comes back as `unknown` (a later step can hand those to an LLM)."""
import re
import shutil
from dataclasses import dataclass, field
from types import MappingProxyType

from assistant.calc import calculate, speak_number, words_to_digits
from assistant.music import platform_for
from assistant.section_intents import parse_section

_EMPTY = MappingProxyType({})


@dataclass(frozen=True)
class Intent:
    name: str
    args: "MappingProxyType" = field(default=_EMPTY)
    text: str = ""


def _intent(intent_name: str, text: str, /, **args) -> Intent:
    return Intent(intent_name, MappingProxyType(dict(args)), text)


_FILLER = re.compile(r"^(?:(?:ok|okay|hey|well|so|now|alright)\s+)?(?:please|can you|could you|would you|will you|i want you to|i want to|i need you to|go ahead and)\s+(?:do one thing\s+)?")
_TRAILING = re.compile(r"\s+(?:please|for me|now|thanks|thank you)$")


def normalize(text: str) -> str:
    t = re.sub(r"[^\w\s.:/'@+-]", " ", text.lower())          # "@" and "+" stay: they are part of an e-mail address
    t = re.sub(r"\s+", " ", t).strip(" .")
    while True:
        stripped = _TRAILING.sub("", _FILLER.sub("", t)).strip()
        if stripped == t:
            return t
        t = stripped


_SINCE = re.compile(r"\b(?:last|past)\s+(?:(?P<n>\d+|an?)\s+)?(?P<u>day|week|month|year)s?\b")


def mail_since(t: str) -> str:
    """"…in the last 3 months" -> "3m" (Gmail's newer_than: d, m or y; weeks become days); "" when no period is given."""
    m = _SINCE.search(words_to_digits(t))
    if not m:
        return ""
    n = 1 if m.group("n") in (None, "a", "an") else int(m.group("n"))
    unit = m.group("u")
    return f"{n * 7}d" if unit == "week" else f"{n}{ {'day': 'd', 'month': 'm', 'year': 'y'}[unit] }" if n else ""


def _percent(t: str):
    m = re.search(r"(\d{1,3})\s*(?:%|percent)?", words_to_digits(t))
    return min(100, int(m.group(1))) if m else None


SEARCH_SITES = ("youtube", "wikipedia", "github", "amazon", "maps", "google maps", "reddit", "stack overflow")
_SITES_RE = "|".join(re.escape(x) for x in SEARCH_SITES)
_SITE_SEARCH = re.compile(rf"^(?:search|look up|find)\s+(?P<site>{_SITES_RE})\s+(?:for\s+)?(?P<q>.+)$")
_SITE_SEARCH_AFTER = re.compile(rf"^(?:search|look up|find|google)\s+(?:for\s+)?(?P<site>.+?)\s+(?:on|in|at)\s+(?:the\s+)?(?P<q>{_SITES_RE})$")
_FOLDER = re.compile(r"^(?:open|show|go to|browse)\s+(?:the\s+|my\s+)?(downloads?|documents?|pictures?|photos|music|videos?|desktop|home|projects)(?:\s+(?:folder|directory))?$")
_SITE = re.compile(r"^(?:[\w-]+\.)+(?:com|org|net|io|dev|in|ai|app|co|edu|gov)(?:/\S*)?$")
_WEB_SEARCH = re.compile(r"^(?:search(?: the web| google| online)?(?: for)?|google|look up|look for|find out)\s+(.+)$")
_OPEN = re.compile(r"^(?:open|launch|start|run|fire up|bring up)\s+(?:the\s+|my\s+|up\s+)?(.+)$")
_CLOSE = re.compile(r"^(?:close|quit|exit|kill|stop|terminate)\s+(?:the\s+|my\s+)?(.+)$")
_GOTO = re.compile(r"^(?:go to|open|visit|browse to|take me to)\s+(?:the\s+)?(?:website\s+|site\s+|url\s+)?(.+)$")


_NOVA_NOUN = r"(?:the\s+|my\s+)?nova(?:\s+(?:app|window|dashboard|application))?"
_SHOW_NOVA = re.compile(rf"^(?:open|show|launch|start|bring up|wake up|switch to)\s+{_NOVA_NOUN}$|^show yourself$|^open yourself$")
_HIDE_NOVA = re.compile(rf"^(?:hide|close|minimi[sz]e|quit|exit)\s+{_NOVA_NOUN}$|^hide yourself$")


_WHO = r"(?P<who>[a-z][a-z' .-]*?)"
_VIA = r"(?:\s+(?:on|in|via|over)\s+teams)?"
_SAYING = r"(?:\s+(?:saying|that says|that|to say|with the message|and say|and tell (?:him|her|them))\s+(?P<body>.+))?"
_MESSAGE_PATTERNS = [re.compile(p + "$") for p in (
    rf"^(?:open|launch|start)\s+(?:the\s+)?teams(?:\s+app)?\s+and\s+(?:(?:send|write)\s+(?:a\s+)?)?(?:message|msg|text)\s+(?:to\s+)?{_WHO}{_SAYING}",
    rf"^(?:send|write)\s+(?:a\s+)?(?:teams\s+)?(?:message|msg|text)\s+to\s+{_WHO}{_VIA}{_SAYING}",
    rf"^(?:message|text|ping)\s+{_WHO}{_VIA}{_SAYING}",
)]


_EMAIL_WHO = r"(?P<who>[a-z0-9][a-z0-9@.+_' -]*?)"
_EMAIL_PROV = r"(?:\s+(?:on|in|using|via|with|through)\s+(?P<prov>gmail|outlook))?"
_EMAIL_BODY = r"(?:\s+(?:saying|that says|that|about|regarding|to say|and say|with the message)\s+(?P<body>.+))?"
_EMAIL_PATTERNS = [re.compile(p + "$") for p in (
    rf"^(?!.*\bon\s+(?:teams|slack)\b)(?:write|compose|draft|send|create)\s+(?:a\s+|an\s+|new\s+)*(?:e-?mail|mail|message|msg)\s+(?:to\s+)(?=(?:gmail|outlook|e-?mail)\b|\S*@)(?:(?:gmail|outlook|e-?mail)\s*[-:]?\s*)?{_EMAIL_WHO}{_EMAIL_PROV}{_EMAIL_BODY}",
    rf"^(?:write|compose|draft|send|create|start|open)\s+(?:a\s+|an\s+|new\s+)*(?:(?:(?:gmail|outlook)\s+)?(?:e-?mail|mail)|gmail|outlook)\s+(?:to\s+){_EMAIL_WHO}{_EMAIL_PROV}{_EMAIL_BODY}",
    rf"^(?:e-?mail|mail)\s+{_EMAIL_WHO}{_EMAIL_PROV}{_EMAIL_BODY}",
)]


def _original_tail(raw: str, body: str) -> str:
    """`body` was cut out of the normalised (lower-cased, unpunctuated) sentence; give back the user's own words, capitalisation and punctuation,
    by finding the same run of words in what was actually said (at the end first, then anywhere)."""
    words = body.split()
    n = len(words)
    if not n:
        return body
    clean = lambda w: re.sub(r"[^\w']", "", w).lower()
    tokens = raw.strip().split()
    for start in [len(tokens) - n, *range(len(tokens) - n - 1, -1, -1)]:
        if start >= 0 and [clean(t) for t in tokens[start:start + n]] == [clean(w) for w in words]:
            return " ".join(tokens[start:start + n])
    return body


_NOT_A_CLICK = frozenset({"play", "pause", "next", "previous", "power", "volume", "mute", "unmute", "stop", "first", "top", "result"})   # media, system and search phrases have their own rules


def parse(text: str) -> Intent:
    t = normalize(text)
    if not t:
        return _intent("unknown", text)

    # --- power / session (checked first: "turn off" must not become an app launch) ---
    if re.fullmatch(r"(?:lock|lock (?:the )?(?:screen|computer|laptop|pc|session))", t):
        return _intent("lock", text)
    if re.fullmatch(r"(?:suspend|sleep|go to sleep|put (?:the )?(?:computer|laptop|pc|system) to sleep|put it to sleep)", t):
        return _intent("suspend", text)
    if re.fullmatch(r"(?:hibernate|hibernate (?:the )?(?:computer|laptop|pc|system)|put (?:the )?(?:computer|laptop|pc|system) (?:in|into) hibernat(?:e|ion)|go (?:in|into) hibernat(?:e|ion))", t):
        return _intent("hibernate", text)
    if re.fullmatch(r"(?:reboot|restart|restart (?:the )?(?:computer|laptop|pc|system)|reboot (?:the )?(?:computer|laptop|pc|system))", t):
        return _intent("reboot", text)
    if re.fullmatch(r"(?:shut ?down|power off|power down|turn off|shut (?:the )?(?:computer|laptop|pc|system) down|"
                    r"shut ?down (?:the )?(?:computer|laptop|pc|system)|turn off (?:the )?(?:computer|laptop|pc|system))", t):
        return _intent("shutdown", text)
    if re.fullmatch(r"(?:log ?out|sign out|log me out)", t):
        return _intent("logout", text)

    # --- audio ---
    if re.fullmatch(r"(?:un ?mute|turn (?:the )?sound on|unmute (?:the )?(?:volume|sound))", t):
        return _intent("volume_unmute", text)
    if re.fullmatch(r"(?:mute|silence|mute (?:the )?(?:volume|sound|audio))", t):
        return _intent("volume_mute", text)
    if re.search(r"\b(?:volume|sound)\b", t) or re.fullmatch(r"(?:louder|quieter|turn it (?:up|down))", t):
        pct = _percent(t)
        if re.search(r"\b(?:set|to|at)\b", t) and pct is not None:
            return _intent("volume_set", text, percent=pct)
        if re.search(r"\b(?:up|raise|increase|louder|higher)\b", t):
            return _intent("volume_change", text, delta=+10)
        if re.search(r"\b(?:down|lower|decrease|reduce|quieter)\b", t):
            return _intent("volume_change", text, delta=-10)
        if pct is not None:
            return _intent("volume_set", text, percent=pct)
    if t in ("louder", "turn it up"):
        return _intent("volume_change", text, delta=+10)
    if t in ("quieter", "turn it down"):
        return _intent("volume_change", text, delta=-10)

    # --- media ---
    if re.fullmatch(r"(?:play|resume|pause|stop|play pause|play (?:some )?music|pause (?:the )?(?:music|song|video|media)|play (?:the )?(?:music|song)|"
                    r"resume (?:the )?(?:music|song|video|media)|stop (?:the )?(?:music|song|video|media))", t):
        return _intent("media_toggle", text)
    if re.fullmatch(r"(?:next|skip|(?:play )?(?:the )?next (?:song|track)|skip (?:this )?(?:song|track))", t):
        return _intent("media_next", text)
    if re.fullmatch(r"(?:previous|go back|(?:play )?(?:the )?(?:previous|last) (?:song|track))", t):
        return _intent("media_previous", text)

    # --- playing music: always Spotify or YouTube Music, the top result opened in Chrome ---
    m = re.match(r"^(?:play|put on|listen to)\s+(?P<q>.+?)(?:\s+(?:on|in|using|with|from|via)\s+(?P<plat>spotify|youtube music|yt music|you tube music|youtube|you tube))?$", t)
    if m and not re.fullmatch(r"(?:some |the |my |a |any )?(?:music|songs?|tracks?|something|anything|video|it|that|again)|(?:the )?(?:next|previous|last).*|.*\b(?:pause|resume|stop)\b.*", m.group("q")):
        return _intent("play_music", text, query=m.group("q").strip(), platform=platform_for(m.group("plat") or ""))

    # --- information ---
    if re.search(r"\bwhat(?:'s| is)? (?:the )?time\b|\bcurrent time\b|\btime is it\b", t) or re.fullmatch(r"(?:and |also |what about )?(?:the )?(?:current )?time(?: now| please)?", t):
        return _intent("time", text)
    if re.search(r"\bwhat(?:'s| is)? (?:the |today's )?(?:date|day)\b|\btoday's date\b|\bwhat day is it\b", t) or re.fullmatch(r"(?:and |also |what about )?(?:the |today's )?(?:current )?date(?: today| now)?", t):
        return _intent("date", text)
    if re.search(r"\bbattery\b", t):
        return _intent("battery", text)
    if re.search(r"\b(?:system|computer|pc|laptop) (?:status|info|usage|health)\b|\bhow(?:'s| is) (?:the |my )?(?:system|computer|pc|laptop)\b|"
                 r"\b(?:cpu|memory|ram|disk) (?:usage|status)\b", t):
        return _intent("system_status", text)

    # --- screenshot / wifi ---
    if re.search(r"\bscreen ?shots?\b", t) and re.match(r"^(?:open|show|view|see|display|bring up|pull up|find|get|go to)\b", t):
        if re.search(r"\b(?:folder|directory|all)\b|\bscreen ?shots$", t) and not re.search(r"\b(?:last|latest|recent|just|new|previous)\b", t):
            return _intent("open_screenshot", text, which="folder")
        return _intent("open_screenshot", text, which="last")        # "open the screenshot you just saved"
    if re.search(r"\b(?:screen ?shots?|screen ?grab|capture|snip)\b", t) and re.match(r"^(?:take|capture|grab|make|snap|get|do|snip)\b|^screen ?shot", t):
        if re.search(r"\b(?:region|area|selection|part|section|selected|portion|rectangle|snip)\b|\bselect\b", t):
            return _intent("screenshot", text, mode="region")
        if re.search(r"\b(?:window|app|active)\b", t):
            return _intent("screenshot", text, mode="window")
        return _intent("screenshot", text, mode="full")
    m = re.fullmatch(r"(?:turn|switch)\s+(on|off)\s+(?:the\s+)?wi-?fi|(?:enable|disable)\s+(?:the\s+)?wi-?fi", t)
    if m:
        on = (m.group(1) == "on") if m.group(1) else t.startswith("enable")
        return _intent("wifi", text, on=on)

    # --- the computer: open apps, disk, processes, commands ---
    kinds, state = r"\b(?:apps?|applications?|windows?|programs?)\b", r"\b(?:open|opened|running|active|using)\b"
    asking = r"\b(?:what|which|show|list|read|tell|see|any|how many)\b"
    if (re.search(kinds, t) and re.search(state, t) and re.search(asking, t) and not re.search(r"\b(?:close|quit|kill|stop|switch|focus)\b", t)) \
            or re.search(r"\bwhat(?:'s| is) (?:currently |right now )?(?:open|running)\b|\bwhat am i working on\b|\bwhat do i have open\b", t):
        return _intent("list_windows", text)
    if re.search(r"\b(?:disk|storage|drive|hard drive)\b.*\b(?:space|usage|full|left|free)\b|\b(?:space|usage|full|left|free)\b.*\b(?:disk|storage|drive)\b", t) \
            and not re.search(r"\b(?:biggest|largest)\b", t):
        return _intent("disk_usage", text)
    if re.search(r"\b(?:biggest|largest|huge|big)\s+(?:files?|folders?)\b|\bwhat(?:'s| is)\s+(?:taking|using|eating)(?: up)?\s+(?:the\s+)?(?:most\s+)?(?:disk\s+|storage\s+)?space\b", t) \
            and not re.search(r"\b(?:in|inside|under|within|of|from)\s+(?:my\s+|the\s+)?[a-z~/]", t):          # "…in my Documents": a place was named: the agent picks the folder
        return _intent("biggest_files", text)
    if re.search(r"\bwhat(?:'s| is)\s+(?:using|eating|hogging|slowing)(?: up| down)?\s+(?:my\s+|the\s+)?(?:cpu|memory|ram|computer|laptop|pc|system)\b|\btop processes\b", t):
        return _intent("top_processes", text)
    # --- NOVA's own sections: notes, projects, docker, workflows, meeting, NOVA's player, theme, tasks (assistant/section_intents.py) ---
    section = parse_section(t, text, _intent, _original_tail)
    if section is not None:
        return section

    m = (re.match(r"^(?:open|start|launch)\s+(?:a\s+|the\s+)?(?:konsole|terminal)\s+and\s+(?:run|execute)\s+(?P<cmd>.+)$", t)
         or re.match(r"^(?:in|using)\s+(?:a\s+|the\s+)?(?:konsole|terminal)\s+(?:run|execute)\s+(?P<cmd>.+)$", t)
         or re.match(r"^(?:run|execute)\s+(?:the\s+)?(?:command\s+)?(?P<cmd>.+)$", t))
    if m and len(m.group("cmd").split()) <= 14:
        cmd, terminal = m.group("cmd"), bool(re.match(r"^(?:open|start|launch|in|using)\b", t))
        admin_tail = re.compile(r"\s+(?:as|with)\s+(?:an?\s+)?(?:administrator|admin|root|sudo)(?:\s+(?:rights|permissions?|privileges?|access))?$")
        term_tail = re.compile(r"\s+(?:in|inside|using)\s+(?:a\s+|the\s+)?(?:konsole|terminal)$")
        admin = False
        while True:                                          # modifiers at the end: "… as administrator", "… in konsole"
            if admin_tail.search(cmd):
                admin, cmd = True, admin_tail.sub("", cmd)
            elif term_tail.search(cmd):
                terminal, cmd = True, term_tail.sub("", cmd)
            else:
                break
        first = cmd.split()[0] if cmd.split() else ""
        explicit = "command" in t.split()[:3] or terminal or admin or (len(cmd.split()) > 1 and bool(shutil.which(first)))
        if cmd.strip() and (explicit or t.startswith("execute")):
            return _intent("run_command", text, command=_original_tail(text, cmd.strip()), admin=admin, terminal=terminal)

    # --- maths, folders, network ---
    value = calculate(t)
    if value is not None:
        return _intent("calculate", text, answer=speak_number(value), spoken=t)
    m = _FOLDER.match(t)
    if m:
        return _intent("open_folder", text, folder=m.group(1))
    if re.search(r"\b(?:my |the )?(?:ip address|ip)\b", t) and re.search(r"\bwhat|show|tell|check\b", t):
        return _intent("ip_address", text)

    # --- calendar, mail, tasks, notes and reminders ("what's on my calendar", "any new email", "add a task…", "remember that…", "remind me in ten minutes to…") ---
    asking = r"\b(?:what|what's|whats|show|read|tell|check|list|any|do i have|have i got|am i|when|how many)\b"
    not_a_command = not re.match(r"^(?:open|launch|start|close|quit|go to|switch|add|create|new|delete|cancel|make|write|send|compose|draft)\b", t)
    if re.match(r"^remind me\b", t):
        return _intent("remind", text, text=text)
    m = (re.match(r"^(?:add|create|make|put)\s+(?:a\s+)?(?:new\s+)?(?:task|to[- ]?do)(?:\s+(?:to|called|named|for|that says))?\s+(?P<title>.+)$", t)
         or re.match(r"^(?:add|put)\s+(?P<title>.+?)\s+(?:to|on|in|onto)\s+(?:my\s+)?(?:tasks?|to[- ]?do(?:\s+list)?|task list)$", t))
    if m:
        return _intent("add_task", text, title=_original_tail(text, m.group("title").strip()))
    m = re.match(r"^(?:remember|note|make a note|take a note|add a note|save a note)(?:\s+(?:that|to|down))?\s+(?P<text>.+)$", t)
    if m:
        return _intent("remember", text, text=_original_tail(text, m.group("text").strip()))
    m = (re.match(r"^(?:recall|find (?:my )?notes?\s+(?:about|on))\s+(?P<q>.+)$", t)
         or re.match(r"^what do i have (?:noted |saved |written )?(?:about|on)\s+(?P<q>.+)$", t)
         or re.match(r"^(?:what|when|where|who|which)\b.*\b(?:did i|have i)\s+(?:note|noted|jot|jotted|remember)\b.*?(?:\b(?:about|on|regarding)\s+(?P<q>.+))?$", t))
    if m:
        return _intent("recall", text, query=(m.groupdict().get("q") or t).strip())
    if not_a_command and re.search(r"\b(?:calendar|schedule|agenda|meetings?|appointments?|events?)\b", t) and re.search(rf"{asking}|\bmy (?:calendar|schedule|agenda)\b", t):
        day = "tomorrow" if "tomorrow" in t else "week" if re.search(r"\bthis week\b|\bthe week\b", t) else "next" if re.search(r"\bnext\b", t) else "today"
        return _intent("agenda", text, day=day)
    if not_a_command and re.search(r"\b(?:new|unread)\s+(?:e-?mails?|mail|messages?)\b|\bcheck\s+(?:my\s+)?(?:e-?mails?|inbox|mail)\b|\bany(?:thing)?\s+new\s+(?:in\s+)?(?:my\s+)?(?:e-?mails?|inbox|mailbox)\b"
                                  r"|\bread\s+(?:my\s+)?(?:e-?mails?|inbox)\b|\bdo i have (?:any )?(?:e-?mails?|mail)\b", t):
        return _intent("unread_mail", text, since=mail_since(t))
    if not_a_command and re.search(r"\b(?:tasks?\b(?!\s+(?:manager|bar|view|switcher))|to[- ]?do\s+list|to-?dos?)\b", t) and re.search(r"\b(?:what|what's|whats|show|read|tell me what|check|any|do i have|have i got|how many)\b|\bmy\b|^list\b", t):
        return _intent("list_tasks", text)

    # --- the screen: "where is the Save button", "what's on my screen" ---
    if re.fullmatch(r"(?:what(?:'s| is) on (?:my |the )?screen|read (?:my |the )?screen(?: to me)?|what do you see(?: on (?:my |the )?screen)?)", t):
        return _intent("read_screen", text)
    m = re.fullmatch(r"where(?:'s| is| are)\s+(?:the\s+|my\s+)?(?P<t>[a-z0-9 .+-]{1,40}?)(?:\s+(?:button|menu|icon|option|tab|link|field|setting)(?:\s+on (?:the |my )?screen)?|\s+on (?:the |my )?screen)", t)
    if m and len(m.group("t").split()) <= 4 and not re.search(r"\b(?:ip|address|nova|battery|time|date|disk)\b", m.group("t")):
        return _intent("where_is", text, target=m.group("t").strip())

    # --- web ---
    m = re.match(r"^(?:search|google|look up|find)\s+(?:for\s+)?(?P<q>.+?)\s+and\s+(?:open|click|go to|visit|show me)\s+(?:on\s+)?(?:the\s+)?(?:first|top|best|number one|1st)\s+(?:result|link|one|page|site)$", t) \
        or re.match(r"^(?:open|click|go to)\s+(?:the\s+)?(?:first|top|best)\s+(?:result|link)\s+(?:for|of|on)\s+(?P<q>.+)$", t)
    if m:
        return _intent("open_top_result", text, query=m.group("q").strip())
    if re.fullmatch(r"(?:open|start|create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:browser\s+|chrome\s+)?tab(?:\s+in\s+(?:chrome|the browser))?|new tab", t):
        return _intent("open_tab", text, url="")
    m = _SITE_SEARCH.match(t) or _SITE_SEARCH_AFTER.match(t)
    if m:
        site, query = (m.group("site"), m.group("q")) if m.group("site") in SEARCH_SITES else (m.group("q"), m.group("site"))
        return _intent("site_search", text, site=site, query=query.strip())
    m = _WEB_SEARCH.match(t)
    if m:
        return _intent("web_search", text, query=m.group(1).strip())
    m = _GOTO.match(t)
    if m and _SITE.match(m.group(1).strip().replace(" dot ", ".")):
        return _intent("open_url", text, url=m.group(1).strip().replace(" dot ", "."))

    # --- typing and key presses ("open Kate and type hello", "type hello in kate", "press control T") ---
    ender = r"(?P<enter>\s+and\s+(?:press|hit)\s+enter)?"
    m = (re.match(rf"^(?:open|launch|start)\s+(?:the\s+)?(?P<app>.+?)\s+and\s+(?:type|write)\s+(?P<text>.+?){ender}$", t)
         or re.match(rf"^(?:type|dictate)\s+(?P<text>.+?)(?:\s+(?:in|into|on)\s+(?:the\s+)?(?P<app>[a-z][a-z0-9 .-]*?))?{ender}$", t))
    if m and m.group("text").strip():
        return _intent("type_text", text, text=_original_tail(text, m.group("text").strip()), enter=bool(m.group("enter")), app=(m.groupdict().get("app") or "").strip())
    key_tok = r"(?:control|ctrl|shift|alt|super|windows|meta|enter|return|tab|escape|esc|space(?: bar)?|backspace|delete|up|down|left|right|home|end|page ?up|page ?down|f\d{1,2}|[a-z0-9])"
    m = re.match(rf"^(?:press|hit|push)\s+(?:the\s+)?(?P<keys>{key_tok}(?:(?:\s*\+\s*|\s+and\s+|\s+plus\s+|\s+){key_tok})*)$", t)
    if m:
        return _intent("press_keys", text, keys=re.sub(r"\bplus\b|\band\b", "+", m.group("keys")).replace("space bar", "space").replace("page up", "pageup").replace("page down", "pagedown"))

    m = (re.match(r"^(?:(?:left )?click|tap)\s+(?:on\s+)?(?:the\s+|my\s+)?(?P<t>[a-z0-9][a-z0-9 .+-]{0,38}?)(?:\s+(?:button|menu|icon|option|tab|link|field))?$", t)
         or re.match(r"^press\s+(?:the\s+)?(?P<t>[a-z0-9][a-z0-9 .+-]{0,38}?)\s+(?:button|icon|link|tab)$", t))
    if m and len(m.group("t").split()) <= 4 and not set(m.group("t").split()) & _NOT_A_CLICK:
        return _intent("click_on", text, target=m.group("t").strip())

    # --- e-mail and Web Apps ---
    for pattern in _EMAIL_PATTERNS:
        m = pattern.match(t)
        if m and 0 < len(m.group("who").split()) <= 8 and m.group("who") not in ("me", "myself", "you", "it", "them"):
            return _intent("email", text, who=m.group("who").strip(), provider=(m.groupdict().get("prov") or next((w for w in ("gmail", "outlook") if re.search(rf"\b{w}\b", t)), "")).strip(),
                           body=_original_tail(text, (m.groupdict().get("body") or "").strip()))
    m = re.match(r"^(?:add|create|make)\s+(?:a\s+)?(?:new\s+)?web ?app\s+(?:called\s+|named\s+|for\s+)?(?P<name>[a-z0-9][a-z0-9 ]*?)\s+(?:with|at|using|from)\s+(?:the\s+)?(?:url\s+|address\s+|link\s+)?(?P<url>\S+)$", t)
    if m:
        return _intent("add_webapp", text, name=m.group("name").strip().title(), url=m.group("url").replace(" dot ", "."))
    if re.search(r"\b(?:what|which|list|show|tell)\b.*\bweb ?apps?\b", t):
        return _intent("list_webapps", text)
    m = re.match(r"^(?:open|launch|show|start|go to)\s+(?:the\s+|my\s+)?(?P<app>.+?)\s+(?:in|inside|within)\s+(?:the\s+)?nova(?:\s+app)?$", t)
    if m:
        return _intent("open_webapp", text, app=m.group("app").strip())

    # --- messages ("message Tarun", "open Teams and message Tarun saying I'll be late", "send a message to Tarun on Teams") ---
    for pattern in _MESSAGE_PATTERNS:
        m = pattern.match(t)
        if m and 0 < len(m.group("who").split()) <= 4 and m.group("who") not in ("me", "myself", "you", "it", "them"):
            return _intent("message", text, who=m.group("who").strip(), body=_original_tail(text, (m.group("body") or "").strip()))

    m = re.match(r"^(?:switch|jump|change)\s+(?:over\s+)?to\s+(?:the\s+)?(?P<app>.+)$|^go\s+to\s+(?:the\s+)?(?P<app2>[a-z][a-z0-9 .-]*?)(?:\s+(?:app|window))?$|^(?:focus|bring up|bring)\s+(?:the\s+)?(?P<app3>.+?)(?:\s+(?:to the front|window|app))?$", t)
    if m:
        target = (m.group("app") or m.group("app2") or m.group("app3") or "").strip()
        if target and target not in ("sleep", "back", "the next one") and "." not in target:
            return _intent("switch_to", text, app=target)

    # --- NOVA itself (before generic apps, so "close nova" hides the window instead of killing a process) ---
    if _SHOW_NOVA.match(t):
        return _intent("show_nova", text)
    if _HIDE_NOVA.match(t):
        return _intent("hide_nova", text)

    # --- apps ---
    m = _CLOSE.match(t)
    if m:
        return _intent("close_app", text, app=m.group(1).strip())
    m = _OPEN.match(t)
    if m:
        return _intent("open_app", text, app=m.group(1).strip())

    return _intent("unknown", text)
