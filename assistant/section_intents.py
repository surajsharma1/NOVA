"""Spoken phrases for NOVA's own sections ("my notes", "start my project Foo", "what containers are running", "stop the meeting", "next track in NOVA's player"),
as rules: instant, offline and deterministic. Anything not matched here falls through to the agent, which has the same tools in its catalogue.

`parse_section(t, text, make, tail)` is called by assistant.intents.parse with the normalised sentence `t`, the raw `text`, the Intent constructor and a helper that
gives back the user's own capitalisation for a piece of the sentence. It returns an Intent or None. Rules here are narrow on purpose: a phrase that could also mean
opening an app ("open docker") is only taken with a clear section word ("open the docker section")."""
import re

_SECTION = (r"(?:home|dashboard|notes?|projects?|docker|containers|workflows?|mail|e-?mail|inbox|workspace|calendar|tasks|contacts|web ?apps?|meetings?|"
            r"music|storage|assistant|settings?|preferences)")
_THE = r"(?:the\s+|my\s+|nova's\s+|nova\s+)*"
_NAMED = r"(?:called\s+|named\s+|titled\s+)?"
_NOVA_PLAYER = r"(?:in|on|from)\s+(?:the\s+)?nova(?:'s)?(?:\s+(?:music\s+)?player|\s+music)?"
_QUOTES = " '\"‘’“”"

_NAV = (re.compile(rf"^(?:open|show|show me|go to|take me to|switch to|bring up|navigate to)\s+{_THE}(?P<s>{_SECTION})\s+(?:section|page|tab|screen|view)(?:\s+(?:in|of)\s+(?:the\s+)?nova)?$"),
        re.compile(rf"^(?:open|show|show me|go to|take me to|switch to|bring up)\s+{_THE}(?P<s>{_SECTION})\s+in\s+(?:the\s+)?nova(?:\s+app)?$"),
        re.compile(rf"^(?:open|go to|take me to|show)\s+nova's\s+(?P<s>{_SECTION})$"))

_LIST_NOTES = re.compile(r"^(?:what(?:'s| is| are)?\s+(?:in\s+)?my\s+notes|(?:list|show|read|tell me|give me)(?:\s+me)?(?:\s+all)?(?:\s+of)?\s+(?:my\s+)?notes|my notes|"
                         r"(?:how many|what)\s+notes\s+do i have|do i have any notes|list(?: of)? notes)$")
_LIST_NOTES_ABOUT = re.compile(r"^(?:list|show)\s+(?:my\s+)?notes\s+(?:about|on|containing|with)\s+(?P<q>.+)$")
_READ_NOTE = (re.compile(rf"^(?:read|open|show|what(?:'s| is) in)\s+(?:me\s+)?(?:my\s+|the\s+)?note\s+{_NAMED}(?P<t>.+)$"),
              re.compile(r"^(?:read|open|show)\s+(?:me\s+)?(?:my\s+|the\s+)(?P<t>.+?)\s+note$"))
_CREATE_NOTE = re.compile(rf"^(?:create|make|add|start|new|write)\s+(?:a\s+)?(?:new\s+)?note\s+(?:called|named|titled)\s+(?P<title>.+?)(?:\s+(?:with|saying|that says|containing|and write|and put)\s+(?P<body>.+))?$")
_APPEND_NOTE = re.compile(r"^(?:add|append|put)\s+(?P<c>.+?)\s+(?:to|in|into)\s+(?:my\s+|the\s+)?(?P<t>.+?)\s+note$")
_PIN_NOTE = (re.compile(r"^(?P<v>pin|unpin)\s+(?:my\s+|the\s+)?(?P<t>.+?)\s+note$"), re.compile(r"^(?P<v>pin|unpin)\s+note\s+(?P<t>.+)$"))
_DELETE_NOTE = (re.compile(rf"^(?:delete|remove|trash|erase)\s+(?:my\s+|the\s+)?note\s+{_NAMED}(?P<t>.+)$"), re.compile(r"^(?:delete|remove|trash|erase)\s+(?:my\s+|the\s+)(?P<t>.+?)\s+note$"))

_LIST_PROJECTS = re.compile(r"^(?:(?:list|show|tell me|what are|what(?:'s| is))\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?(?:my\s+)?projects|my projects|what projects do i have|how many projects do i have|list projects)$")
_START_PROJECT = (re.compile(rf"^(?:start|launch|run|open|fire up|begin)\s+(?:my\s+|the\s+)?project\s+{_NAMED}(?P<n>.+)$"),
                  re.compile(r"^(?:start|launch|fire up)\s+(?:my\s+|the\s+)?(?P<n>.+?)\s+project$"))
_PIN_PROJECT = (re.compile(r"^(?P<v>pin|unpin)\s+(?:my\s+|the\s+)?project\s+(?P<n>.+)$"), re.compile(r"^(?P<v>pin|unpin)\s+(?:my\s+|the\s+)?(?P<n>.+?)\s+project$"))

_LIST_BOXES = re.compile(r"^(?:what(?:'s| is| are)?\s+(?:docker\s+)?containers?\s+(?:are\s+)?(?:running|up)|(?:what|which)\s+containers\s+(?:are\s+)?(?:running|up)|what(?:'s| is) running in docker|"
                         r"(?:list|show)(?:\s+me)?\s+(?:my\s+|the\s+)?(?:running\s+)?(?:docker\s+)?containers|my containers|docker status)$")
_LIST_ALL_BOXES = re.compile(r"^(?:list|show)(?:\s+me)?\s+(?:all\s+)(?:my\s+|the\s+)?(?:docker\s+)?containers$")
_BOX_LOGS = re.compile(r"^(?:show|get|read|tell me|give me)(?:\s+me)?\s+(?:the\s+)?(?:docker\s+)?logs?\s+(?:of|for|from)\s+(?:the\s+)?(?:docker\s+)?(?:container\s+)?(?P<n>.+)$|"
                       r"^docker logs\s+(?:of\s+|for\s+)?(?P<n2>.+)$")
_BOX_ACTION = (re.compile(r"^(?P<a>start|stop|restart)\s+(?:the\s+)?(?:docker\s+)?container\s+(?P<n>.+)$"), re.compile(r"^(?P<a>start|stop|restart)\s+(?:the\s+)?(?P<n>.+?)\s+(?:docker\s+)?container$"))

_LIST_FLOWS = re.compile(r"^(?:(?:list|show|what are|what(?:'s| is))\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?(?:my\s+)?workflows|my workflows|what workflows do i have|list workflows)$")
_RUN_FLOW = (re.compile(rf"^(?:run|start|execute|trigger|launch)\s+(?:my\s+|the\s+)?workflow\s+{_NAMED}(?P<n>.+)$"), re.compile(r"^(?:run|start|execute|trigger)\s+(?:my\s+|the\s+)?(?P<n>.+?)\s+workflow$"))
_FLOW_STATUS = re.compile(r"^(?:workflow status|(?:how(?:'s| is)|what(?:'s| is))\s+(?:the\s+)?workflow(?:\s+doing)?|is (?:the\s+)?workflow\s+(?:done|finished|running|still running|complete))$")
_STOP_FLOW = re.compile(r"^(?:stop|cancel|abort|kill)\s+(?:the\s+|my\s+)?(?:running\s+)?workflow$")

_START_MEETING = re.compile(r"^(?:start|begin)\s+(?:a\s+|the\s+|my\s+)?(?:new\s+)?meeting(?:\s+(?:called|named|titled|about|for)\s+(?P<t>.+))?$")
_STOP_MEETING = re.compile(r"^(?:stop|end|finish|close|wrap up)\s+(?:the\s+|my\s+|this\s+)?meeting$")
_PAUSE_MEETING = re.compile(r"^pause\s+(?:the\s+|my\s+|this\s+)?meeting$")
_RESUME_MEETING = re.compile(r"^(?:resume|continue|unpause)\s+(?:the\s+|my\s+|this\s+)?meeting$")
_MEETING_NOTE = (re.compile(r"^(?:add|put|write|jot down|note)\s+(?P<c>.+?)\s+(?:to|in|into|on)\s+(?:the\s+|my\s+|this\s+)?meeting(?:\s+notes?)?$"),
                 re.compile(r"^(?:add|take|make)\s+(?:a\s+)?meeting\s+note\s+(?:saying\s+|that\s+)?(?P<c>.+)$"))
_MEETING_STATUS = re.compile(r"^(?:meeting status|is (?:there\s+)?a meeting\s+(?:running|in progress|on|going)|how long (?:has|is) (?:the|my) meeting (?:been )?(?:going|running)?)$")
_LAST_MEETING = re.compile(r"^(?:summari[sz]e|what happened in|give me a summary of|summary of|tell me about)\s+(?:the\s+|my\s+)?(?:last|previous|latest)\s+meeting$|^(?:last|latest) meeting(?: summary)?$")

_NOW_PLAYING = re.compile(rf"^(?:what(?:'s| is)\s+(?:currently\s+)?playing|what song is (?:this|playing|on)|now playing|what am i listening to)(?:\s+{_NOVA_PLAYER})?$")
_PLAYER = (re.compile(rf"^(?:play\s+)?(?:the\s+)?(?P<a>next|previous|last)\s+(?:track|song)\s+{_NOVA_PLAYER}$"),
           re.compile(rf"^(?P<a>play|pause|resume|stop)(?:\s+(?:the\s+)?(?:music|player))?\s+{_NOVA_PLAYER}$"),
           re.compile(r"^nova(?:'s)?\s+player\s+(?P<a>play|pause|next|previous|stop)$"))
_PLAYER_ACTIONS = {"next": "next", "previous": "previous", "last": "previous", "play": "play", "resume": "play", "pause": "pause", "stop": "stop"}

_THEME = re.compile(r"^(?:turn on|switch to|use|enable|set|change to|go to)\s+(?:the\s+)?(?:nova's\s+|nova\s+)?(?P<v>dark|system|nova|desktop|kde)\s+(?:theme|mode|colou?rs?)$")
_PERFORMANCE = re.compile(r"^(?:switch to|use|enable|turn on|set)\s+(?:the\s+)?(?P<v>efficient|full|battery saver|power saving|low power)\s+(?:performance\s+)?mode$")
_SPEECH_LANG = re.compile(r"^(?:set|change|switch)\s+(?:the\s+)?(?:speech|listening)\s+language\s+to\s+(?P<v>english and hindi|english|hindi|both)$")
_REPLY_LANG = re.compile(r"^(?:reply|answer|speak|talk|respond)\s+(?:to me\s+)?in\s+(?P<v>english|hindi)$")

_DONE_TASK = (re.compile(r"^(?:mark|set)\s+(?:the\s+)?task\s+(?P<t>.+?)\s+(?:as\s+)?(?:done|complete|completed|finished)$"), re.compile(r"^(?:complete|finish)\s+(?:the\s+)?task\s+(?P<t>.+)$"),
              re.compile(r"^(?:tick off|check off|cross off)\s+(?:the\s+)?(?:task\s+)?(?P<t>.+)$"))
_DELETE_TASK = re.compile(r"^(?:delete|remove)\s+(?:the\s+)?task\s+(?P<t>.+)$")
_CONTACT = (re.compile(r"^(?:find|look up|search for|search)\s+(?:the\s+)?contact\s+(?P<n>.+)$"),
            re.compile(r"^what(?:'s| is)\s+(?P<n>(?!my\b|your\b|the\b)[a-z][a-z .'-]{1,40}?)(?:'s)?\s+(?:e-?mail|phone|number|contact)(?:\s+(?:address|number))?$"))


def _clean(value: str) -> str:
    return (value or "").strip(_QUOTES)


def parse_section(t: str, text: str, make, tail):
    """The Intent for a phrase about one of NOVA's sections, or None."""
    for rule in (_navigation, _notes, _projects, _docker, _workflows, _meeting, _music, _settings, _workspace, _mail):
        found = rule(t, text, make, tail)
        if found is not None:
            return found
    return None


def _first(patterns, t):
    for p in (patterns if isinstance(patterns, tuple) else (patterns,)):
        m = p.match(t)
        if m:
            return m
    return None


def _navigation(t, text, make, tail):
    m = _first(_NAV, t)
    return make("open_section", text, name=m.group("s")) if m else None


def _notes(t, text, make, tail):
    if _LIST_NOTES.match(t):
        return make("list_notes", text)
    if (m := _LIST_NOTES_ABOUT.match(t)):
        return make("list_notes", text, query=_clean(m.group("q")))
    if (m := _CREATE_NOTE.match(t)):
        args = {"title": _clean(tail(text, m.group("title")))}
        if m.group("body"):
            args["content"] = _clean(tail(text, m.group("body")))
        return make("create_note", text, **args)
    if (m := _first(_PIN_NOTE, t)):
        return make("pin_note", text, title=_clean(m.group("t")), pinned=m.group("v") == "pin")
    if (m := _first(_DELETE_NOTE, t)):
        return make("delete_note", text, title=_clean(m.group("t")))
    if (m := _first(_READ_NOTE, t)):
        return make("read_note", text, title=_clean(m.group("t")))
    if not re.search(r"\bmeeting\b", t) and (m := _APPEND_NOTE.match(t)):
        return make("append_to_note", text, title=_clean(m.group("t")), content=_clean(tail(text, m.group("c"))))
    return None


def _projects(t, text, make, tail):
    if _LIST_PROJECTS.match(t):
        return make("list_projects", text)
    if (m := _first(_PIN_PROJECT, t)):
        return make("pin_project", text, name=_clean(m.group("n")), pinned=m.group("v") == "pin")
    if (m := _first(_START_PROJECT, t)):
        return make("start_project", text, name=_clean(m.group("n")))
    return None


def _docker(t, text, make, tail):
    if _LIST_ALL_BOXES.match(t):
        return make("list_containers", text, show_all=True)
    if _LIST_BOXES.match(t):
        return make("list_containers", text)
    if (m := _BOX_LOGS.match(t)):
        return make("container_logs", text, name=_clean(m.group("n") or m.group("n2")))
    if (m := _first(_BOX_ACTION, t)):
        return make("container_action", text, action=m.group("a"), name=_clean(m.group("n")))
    return None


def _workflows(t, text, make, tail):
    if _LIST_FLOWS.match(t):
        return make("list_workflows", text)
    if _STOP_FLOW.match(t):
        return make("stop_workflow", text)
    if _FLOW_STATUS.match(t):
        return make("workflow_status", text)
    if (m := _first(_RUN_FLOW, t)):
        return make("run_workflow", text, name=_clean(m.group("n")))
    return None


def _meeting(t, text, make, tail):
    if (m := _first(_MEETING_NOTE, t)):
        return make("add_meeting_note", text, content=_clean(tail(text, m.group("c"))))
    if (m := _START_MEETING.match(t)):
        return make("start_meeting", text, **({"title": _clean(tail(text, m.group("t")))} if m.group("t") else {}))
    for pattern, tool in ((_STOP_MEETING, "stop_meeting"), (_PAUSE_MEETING, "pause_meeting"), (_RESUME_MEETING, "resume_meeting"),
                          (_MEETING_STATUS, "meeting_status"), (_LAST_MEETING, "last_meeting_summary")):
        if pattern.match(t):
            return make(tool, text)
    return None


def _music(t, text, make, tail):
    if _NOW_PLAYING.match(t):
        return make("now_playing", text)
    m = _first(_PLAYER, t)
    return make("music_command", text, action=_PLAYER_ACTIONS[m.group("a")]) if m else None


def _settings(t, text, make, tail):
    for pattern, name in ((_THEME, "theme"), (_PERFORMANCE, "performance"), (_SPEECH_LANG, "speech language"), (_REPLY_LANG, "reply language")):
        if (m := pattern.match(t)):
            return make("set_setting", text, name=name, value=m.group("v"))
    return None


def _workspace(t, text, make, tail):
    if (m := _DELETE_TASK.match(t)):
        return make("delete_task", text, title=_clean(m.group("t")))
    if (m := _first(_DONE_TASK, t)):
        return make("complete_task", text, title=_clean(m.group("t")))
    if (m := _first(_CONTACT, t)):
        return make("find_contact", text, name=_clean(m.group("n")))
    return None


# ---- mail (Gmail): "what's unread" and "check my inbox" are older rules (assistant.office); these are the rest
_MAIL = r"(?:e-?mails?|mails?|messages?)"
_FROM = r"(?:\s+(?:from|by|about|regarding|on)\s+(?P<q>.+))?"
_READ_MAIL = re.compile(rf"^(?:read|open|show|what(?:'s| is| does))(?:\s+me)?\s+(?:my\s+|the\s+)?(?:latest|last|newest|most recent|first|new)\s+{_MAIL}{_FROM}$")
_READ_MAIL_FROM = re.compile(rf"^(?:read|open|show)(?:\s+me)?\s+(?:the\s+|my\s+)?{_MAIL}\s+(?:from|by|about)\s+(?P<q>.+)$")
_SEARCH_MAIL = (re.compile(rf"^(?:search|look|find|check)\s+(?:my\s+)?(?:{_MAIL}|inbox|gmail)\s+(?:for|about)\s+(?P<q>.+)$"),
                re.compile(rf"^(?:find|show|list)(?:\s+me)?\s+(?:all\s+)?(?:my\s+)?{_MAIL}\s+(?:from|about|with|containing)\s+(?P<q>.+)$"))
_REPLY_MAIL = (re.compile(rf"^reply\s+to\s+(?:the\s+|my\s+)?(?:(?:latest|last|newest)\s+{_MAIL}|(?P<q>.+?))\s+(?:saying|and say|with|that says|telling (?:him|her|them))\s+(?P<b>.+)$"),
               re.compile(rf"^(?:reply|respond)\s+(?:to\s+)?(?:(?:this|that)\s+{_MAIL}\s+)?(?:saying|and say|with)\s+(?P<b>.+)$"))
_ARCHIVE_MAIL = re.compile(rf"^archive\s+(?:the\s+|my\s+|this\s+|that\s+)?(?:(?:latest|last|newest)\s+)?{_MAIL}{_FROM}$")
_TRASH_MAIL = re.compile(rf"^(?:delete|trash|bin)\s+(?:the\s+|my\s+|this\s+|that\s+)?(?:(?:latest|last|newest)\s+)?{_MAIL}{_FROM}$")
_MARK_MAIL = (re.compile(rf"^(?:mark|set)\s+(?:the\s+|my\s+|this\s+|that\s+)?(?:(?:latest|last|newest)\s+)?{_MAIL}{_FROM}\s+as\s+(?P<a>read|unread)$"),
              re.compile(rf"^(?P<a>star)\s+(?:the\s+|my\s+|this\s+|that\s+)?(?:(?:latest|last|newest)\s+)?{_MAIL}{_FROM}$"))


_MAIL_SUMMARY = re.compile(rf"^(?:what(?:'s| is)\s+(?:unread|new)\s+in\s+(?:my\s+)?(?:{_MAIL}|inbox|gmail)|(?:mail|inbox|gmail)\s+summary|summari[sz]e\s+my\s+(?:{_MAIL}|inbox)|how many unread\s+(?:{_MAIL}\s+)?do i have)$")


def _mail(t, text, make, tail):
    if _MAIL_SUMMARY.match(t):
        return make("mail_summary", text)
    if (m := _READ_MAIL.match(t)) or (m := _READ_MAIL_FROM.match(t)):
        return make("read_email", text, **_query(m))
    if (m := _first(_SEARCH_MAIL, t)):
        return make("search_mail", text, query=_clean(m.group("q")))
    if (m := _first(_REPLY_MAIL, t)):
        return make("reply_email", text, body=_clean(tail(text, m.group("b"))), **_query(m))
    if (m := _ARCHIVE_MAIL.match(t)):
        return make("archive_email", text, **_query(m))
    if (m := _TRASH_MAIL.match(t)):
        return make("trash_email", text, **_query(m))
    if (m := _first(_MARK_MAIL, t)):
        return make("mark_email", text, action=m.group("a"), **_query(m))
    return None


def _query(m) -> dict:
    """The "from Sam" part of a mail phrase, as a Gmail search; nothing when the user meant the latest one."""
    q = (m.groupdict().get("q") or "").strip()
    return {"query": _clean(q)} if q else {}
