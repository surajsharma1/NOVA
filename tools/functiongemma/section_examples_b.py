"""A second, much wider batch of training phrasings for NOVA's section tools (meeting, music, storage, settings, workspace, navigation).

    from section_examples_b import EXAMPLES_B      # list[(user phrase, tool name, args)]

Same shape and rules as section_examples.EXAMPLES (lower case, speech-recogniser style, `args` holds only what the phrase says) but with many more sentence
shapes and values per tool, ~10% Hinglish and ~8% typos / mis-heard words. No phrase repeats one in section_examples.py (tests/test check this).
Plain "next song" / "set the volume to 40" are deliberately absent: they belong to the older media_next / volume_set tools."""


def _rows(tool: str, *items) -> list:
    return [(i, tool, {}) if isinstance(i, str) else (i[0], tool, dict(i[1])) for i in items]


def _fill(tool: str, templates, values, key) -> list:
    """Cross templates with values: each template has {v}; a value is a string or a tuple (spoken, canonical)."""
    out = []
    for n, tpl in enumerate(templates):
        for v in values[n::len(templates)] if len(values) >= len(templates) else values:
            spoken, canon = (v, v) if isinstance(v, str) else v
            out.append((tpl.format(v=spoken), tool, {key: canon}))
    return out


# ---------------------------------------------------------------- meeting
_START = _rows("start_meeting",
    "start meeting", "okay nova start a meeting", "hey nova begin the meeting", "can you start a meeting for me", "could you please start a meeting",
    "i was wondering if you can start a meeting", "so start the meeting now", "kick off a meeting", "let's start a meeting", "start recording a meeting",
    "i need to start a meeting", "new meeting", "start a meeting session", "begin a new meeting session", "fire up a meeting", "open a meeting and start the timer",
    "start the meeting timer", "we are about to begin start a meeting", "meeting shuru kar do", "nova meeting start karo", "ek meeting shuru karo", "naya meeting chalu karo",
    "meeting begin karo please", "start a meting", "stat a meeting", "begin meeting now",
    ("start a meeting called team sync", {"title": "team sync"}), ("start a meeting titled quarterly review", {"title": "quarterly review"}),
    ("begin a meeting for the budget discussion", {"title": "budget discussion"}), ("okay nova start a meeting about the product launch", {"title": "product launch"}),
    ("could you start a meeting called one on one with sam", {"title": "one on one with sam"}), ("start the client call meeting", {"title": "client call"}),
    ("new meeting called weekly planning", {"title": "weekly planning"}), ("start meeting retro", {"title": "retro"}), ("i'd like to start a meeting named hiring sync", {"title": "hiring sync"}),
    ("start a meeting with the title kickoff", {"title": "kickoff"}), ("let's begin a meeting called demo day", {"title": "demo day"}),
    ("start a meeting on the new onboarding flow", {"title": "new onboarding flow"}), ("hey start a meeting called standup", {"title": "standup"}),
    ("so start a meeting for the architecture review", {"title": "architecture review"}), ("kick off a meeting called all hands", {"title": "all hands"}),
    ("please begin a meeting called vendor negotiation", {"title": "vendor negotiation"}), ("meeting shuru karo called design sync", {"title": "design sync"}),
    ("project review ki meeting start karo", {"title": "project review"}), ("start a meeting called interview with anita", {"title": "interview with anita"}),
    ("strat a meeting called sprint demo", {"title": "sprint demo"}), ("start a meeting called customer feedback", {"title": "customer feedback"}),
    ("begin a meeting titled security briefing", {"title": "security briefing"}), ("start the meeting lunch and learn", {"title": "lunch and learn"}))

_STOP = _rows("stop_meeting",
    "stop meeting", "end meeting", "okay nova end the meeting", "hey stop the meeting", "can you stop the meeting", "could you end the meeting for me please",
    "i was wondering if you can stop the meeting", "so we're done end the meeting", "that's it for today end the meeting", "stop the meeting and save everything",
    "finish up the meeting", "terminate the meeting", "end the current meeting", "stop the current meeting", "conclude the meeting", "close out the meeting",
    "we are finished stop the meeting", "stop recording the meeting", "end my meeting now", "save the notes and stop the meeting", "stop the meeting timer and save",
    "meeting is done stop it", "nova stop the meeting", "meeting stop karo", "meeting ko band kar do", "meeting khatam kar do", "meeting end karo please",
    "bas meeting band karo", "ab meeting stop kar do", "meeting samapt karo", "end the meetng", "stop the meting", "emd the meeting", "wrap this meeting up",
    "that's a wrap stop the meeting", "ok the call is over end the meeting", "please stop the meeting now", "go ahead and end the meeting", "yeah stop the meeting",
    "turn off the meeting", "shut down the meeting", "stop and save the meeting", "ok we're done here stop the meeting", "i'm finished with the meeting stop it",
    "stop the meeting session", "end the meeting session")

_PAUSE = _rows("pause_meeting",
    "pause meeting", "okay nova pause the meeting", "hey pause the meeting", "could you pause the meeting for a bit", "i was wondering if you can pause the meeting",
    "so pause the meeting", "pause the meeting for five minutes", "pause the meeting we're taking a break", "hold the meeting", "put the meeting on hold",
    "pause the timer on the meeting", "pause the running meeting", "pause the current meeting", "stop the meeting timer for now", "temporarily pause the meeting",
    "lunch break pause the meeting", "hold on pause the meeting", "freeze the meeting", "suspend the meeting", "pause meeting recording", "give us a minute pause the meeting",
    "let's take ten pause the meeting", "pause that meeting", "nova pause the meeting please", "meeting pause karo", "meeting ko thodi der ke liye pause karo",
    "meeting ruko", "meeting hold karo", "meeting ka timer pause karo", "abhi meeting pause kar do", "meeting thoda rok do", "pause the meetng", "paus the meeting",
    "pause da meeting", "can you hold the meeting timer", "stop the clock on the meeting for now", "brb pause the meeting", "pause my current meeting",
    "pause the meeting session", "take a pause in the meeting", "pause the meeting right now", "meeting timer ko roko", "please pause meeting", "pause meeting timer",
    "we need a break pause the meeting")

_RESUME = _rows("resume_meeting",
    "resume meeting", "okay nova resume the meeting", "hey resume the meeting", "could you resume the meeting", "i was wondering if you can resume the meeting",
    "so resume the meeting", "unpause meeting", "the break is over resume the meeting", "we're back continue the meeting", "restart the meeting timer",
    "resume the paused meeting", "resume the meeting timer", "continue with the meeting", "pick the meeting back up", "get the meeting going again", "start the meeting again",
    "un pause the meeting", "take the meeting off hold", "back to the meeting resume it", "okay let's continue the meeting", "resume that meeting", "nova resume the meeting please",
    "meeting continue karo", "meeting dobara shuru karo", "meeting wapas chalu karo", "meeting resume kar do", "ab meeting phir se chalu karo", "meeting ka timer phir se chalao",
    "pause khatam meeting continue karo", "resume the meetng", "ressume the meeting", "resume da meeting", "continue meeting", "go on with the meeting",
    "we're ready resume the meeting", "i'm back resume my meeting", "resume my paused meeting", "resume the meeting now", "lets pick up the meeting again",
    "turn the meeting timer back on", "carry on with my meeting", "resume meeting recording", "yes resume the meeting", "end the break and resume the meeting",
    "okay resume meeting please")

_NOTES = [
    ("add a meeting note saying we need a new logo", "we need a new logo"), ("note down that the deadline is next friday", "the deadline is next friday"),
    ("add to the meeting notes the client wants a demo", "the client wants a demo"), ("okay nova add a note to the meeting follow up with legal", "follow up with legal"),
    ("meeting note ravi will send the slides", "ravi will send the slides"), ("write down in the meeting that the budget is fifty thousand", "the budget is fifty thousand"),
    ("note that priya will lead the migration", "priya will lead the migration"), ("could you add a note to the meeting saying review pricing", "review pricing"),
    ("i was wondering if you can add to the meeting notes book the conference room", "book the conference room"),
    ("hey add a note action item send the contract", "action item send the contract"), ("record in the meeting that the launch is delayed", "the launch is delayed"),
    ("add a note to this meeting saying the server migration starts monday", "the server migration starts monday"),
    ("meeting notes add schedule a follow up", "schedule a follow up"), ("add decision go with option b to the meeting", "decision go with option b"),
    ("make a note in the meeting about the new hire", "the new hire"), ("put in the meeting notes that sam is out tomorrow", "sam is out tomorrow"),
    ("take a note in the meeting cut the scope of phase two", "cut the scope of phase two"), ("add a note saying everyone agreed on the plan to the meeting", "everyone agreed on the plan"),
    ("log in the meeting notes that we reviewed the roadmap", "we reviewed the roadmap"), ("add an action item to the meeting email the summary", "email the summary"),
    ("so add a meeting note ask finance about the invoice", "ask finance about the invoice"), ("jot in the meeting that the demo went well", "the demo went well"),
    ("write in the meeting notes next sync is on thursday", "next sync is on thursday"), ("add this to the meeting notes we need more testers", "we need more testers"),
    ("meeting note rahul is blocked on the api", "rahul is blocked on the api"), ("add to meeting notes update the wiki", "update the wiki"),
    ("note for this meeting customer wants dark mode", "customer wants dark mode"), ("add a note to the current meeting call the supplier", "call the supplier"),
    ("save a note in the meeting saying the release is on track", "the release is on track"), ("put down in the meeting that we need approval from hr", "we need approval from hr"),
    ("add the point about hiring to the meeting notes", "the point about hiring"), ("meeting mein note likho kal tak report bhejni hai", "kal tak report bhejni hai"),
    ("meeting notes mein add karo client ko call karna hai", "client ko call karna hai"), ("meeting me note karo budget approve ho gaya", "budget approve ho gaya"),
    ("meeting ke notes mein likh do next week review hai", "next week review hai"), ("meeting note add karo design final hai", "design final hai"),
    ("add a meeting not saying ship it friday", "ship it friday"), ("add a note to the meting saying hire two devs", "hire two devs"),
    ("meeting note send invites", "send invites"), ("add a note to the meeting remind me to update the sheet", "remind me to update the sheet"),
    ("add to the meeting action item draft the proposal", "action item draft the proposal"), ("note in the meeting that the vendor quoted ten thousand", "the vendor quoted ten thousand"),
    ("add a note to the meeting saying we are over budget", "we are over budget"), ("please add a meeting note test the checkout flow", "test the checkout flow"),
    ("what was said add it to the meeting notes launch party on friday", "launch party on friday"), ("write in the meeting notes need a decision by monday", "need a decision by monday"),
    ("add a note to my meeting saying follow up with anita", "follow up with anita"), ("jot down in the meeting that tarun owns the rollout", "tarun owns the rollout")]
_ADD_NOTE = [(p, "add_meeting_note", {"content": c}) for p, c in _NOTES]

_STATUS = _rows("meeting_status",
    "status of the meeting", "is a meeting going on", "is there a meeting running", "is my meeting still running", "okay nova what's the meeting status",
    "hey is a meeting on", "could you tell me if a meeting is running", "i was wondering if there is a meeting in progress", "so how long has this meeting been running",
    "how long have we been in this meeting", "how much time has the meeting taken", "what's the meeting timer at", "meeting timer", "meeting duration so far",
    "how many minutes into the meeting are we", "is the meeting still on", "is the meeting running or paused", "are we recording a meeting", "is anything recording right now",
    "do i have a meeting running", "what is the title of the current meeting", "what's the name of the running meeting", "current meeting", "any meeting in progress",
    "is a meeting active", "tell me the meeting status", "check if a meeting is running", "has the meeting started", "how long into the meeting are we",
    "meeting ka status batao", "meeting abhi chal rahi hai kya", "kya meeting chalu hai", "meeting kitne der se chal rahi hai", "meeting ka time batao",
    "abhi koi meeting chal rahi hai", "meeting ka timer kitna hua", "meting status", "is a meeting runing", "meeting sttus", "whats the meeting time so far",
    "is the meeting paused right now", "give me the status of my meeting", "current meeting status", "how long has my meeting been going on",
    "is my meeting on pause")

_LAST = _rows("last_meeting_summary",
    "last meeting", "my last meeting", "summary of last meeting", "okay nova summarise my last meeting", "hey what happened in my last meeting",
    "could you give me the summary of the last meeting", "i was wondering if you can summarize the last meeting", "so what was discussed in the last meeting",
    "what were the notes from my last meeting", "read the notes of the last meeting", "read me my last meeting notes", "show me the last meeting summary",
    "what did we decide in the last meeting", "what were the action items from the last meeting", "recap the last meeting", "give me a recap of my previous meeting",
    "tell me about the meeting that just ended", "how long was my last meeting", "what was my last meeting about", "what was the title of the last meeting",
    "summarize the meeting i just finished", "summary of the meeting that just ended", "the latest meeting summary", "most recent meeting summary",
    "what did i note in my last meeting", "remind me what happened in the last meeting", "what was said in the previous meeting", "brief me on my last meeting",
    "can you recap the last meeting for me", "pichli meeting ka summary batao", "last meeting ka summary sunao", "pichli meeting mein kya hua tha",
    "meeting ke notes padho", "aakhri meeting ke notes batao", "pichli meeting ke notes dikhao", "last meeting ka recap do", "last meting summary",
    "sumarise the last meeting", "summery of my last meeting", "what did we talk about in the last meeting", "go over the notes of the last meeting",
    "previous meeting notes", "last meeting notes", "give me the notes from the meeting before", "what were the key points of the last meeting",
    "what happened at my last meeting")

# ---------------------------------------------------------------- music
_NOW = _rows("now_playing",
    "now playing in nova", "what is nova's player playing", "what's on in the music player", "what's playing right now", "okay nova what's playing",
    "hey what song is playing", "could you tell me what's playing", "i was wondering what song this is", "so what's the current track", "which song is playing now",
    "what track is this", "what is this song called", "name of the song playing", "what's the name of this track", "what am i hearing right now", "who is the artist of this song",
    "who's singing this", "which artist is playing", "tell me what song is on", "what is playing on my computer", "what is playing on the desktop",
    "is anything playing", "is music playing right now", "is something playing", "which album is this", "what's the song on right now", "current song",
    "current track", "what's currently playing", "show me what's playing", "what music is on", "what was that song", "song name please", "identify the current song",
    "what's the title of the song playing", "tell me the current track and artist", "what are we listening to", "what music am i listening to",
    "kya chal raha hai music mein", "abhi kaun sa gaana chal raha hai", "yeh kaun sa gaana hai", "gaane ka naam batao", "abhi kya baj raha hai",
    "ye gana kiska hai", "kaun gaa raha hai ye", "whats plying now", "what song is plaing", "now plying", "whats the current sog", "wats playing")

_MUSIC = [
    ("pause nova's player", "pause"), ("pause the music in nova", "pause"), ("could you pause the player in nova", "pause"), ("hey pause the track in the nova music page", "pause"),
    ("please pause the nova music player", "pause"), ("pause playback in nova's player", "pause"), ("hold the music in nova's player", "pause"),
    ("play nova's player", "play"), ("start nova's music player", "play"), ("resume the music in nova", "play"), ("okay nova play the player", "play"),
    ("hit play in nova's player", "play"), ("continue playing in nova's music player", "play"), ("unpause nova's player", "play"), ("play the nova music player", "play"),
    ("could you resume playback in nova's player", "play"), ("start playback in nova's player", "play"),
    ("toggle the nova player", "toggle"), ("play pause in nova's player", "toggle"), ("flip play and pause on nova's player", "toggle"),
    ("toggle playback in nova's music player", "toggle"), ("play or pause nova's player", "toggle"),
    ("stop the music in nova's player", "stop"), ("stop nova's music player", "stop"), ("stop playback in nova's player", "stop"), ("halt the nova player", "stop"),
    ("please stop the player in nova", "stop"), ("kill the music in nova's player", "stop"),
    ("skip to the next track in nova's player", "next"), ("next song in nova's music player", "next"), ("go to the next track in nova", "next"),
    ("skip this one in nova's player", "next"), ("could you skip ahead in nova's player", "next"), ("hey next track on the nova player", "next"),
    ("advance to the next track in nova's music page", "next"), ("nova player skip forward", "next"), ("play the next one in nova's player", "next"),
    ("go back to the previous track in nova's player", "previous"), ("previous song in nova's music player", "previous"), ("play the last track again in nova's player", "previous"),
    ("rewind to the previous track in nova", "previous"), ("go to the last song in nova's player", "previous"), ("could you go back a track in nova's player", "previous"),
    ("nova player previous track", "previous"), ("take me back a song in nova's music player", "previous"), ("skip back in nova's player", "previous"),
    ("nova ke player mein gaana pause karo", "pause"), ("nova ke music player mein gaana chalao", "play"), ("nova player mein pichla gaana lagao", "previous"),
    ("nova ke player mein agla gaana chalao", "next"), ("nova ka player band karo", "stop"), ("nova player me gaana play karo", "play"),
    ("pause nova's plyer", "pause"), ("nova player nxt song", "next"), ("pasue the nova player", "pause"), ("previus track in nova's player", "previous")]
_MUSIC_ROWS = [(p, "music_command", {"action": a}) for p, a in _MUSIC]
_VOL = [("set nova's player volume to {n}", "{n}"), ("nova's music player volume {n}", "{n}"), ("turn nova player volume to {n} percent", "{n}"),
        ("make the volume in nova's player {n}", "{n}"), ("could you set the volume in nova's music player to {n}", "{n}"), ("nova player volume at {n}", "{n}"),
        ("put the nova player on volume {n}", "{n}"), ("change the music page volume to {n}", "{n}"), ("nova ke player ki volume {n} karo", "{n}")]
_VOLUMES = (5, 10, 15, 25, 30, 35, 45, 50, 55, 60, 65, 75, 80, 85, 90, 100, 0)
_MUSIC_ROWS += [(tpl.format(n=_VOLUMES[(i * 2 + j) % len(_VOLUMES)]), "music_command", {"action": "volume", "value": _VOLUMES[(i * 2 + j) % len(_VOLUMES)]})
                for i, (tpl, _) in enumerate(_VOL) for j in range(2)]

# ---------------------------------------------------------------- storage
_STORAGE = _rows("storage_cleanups",
    "storage cleanups", "cleanups", "okay nova what cleanups are there", "hey what can i clean up on this computer", "could you list the cleanups storage offers",
    "i was wondering what i can clean up", "so how can i free some disk space", "what can i delete to get space back", "show me the storage cleanups",
    "what's taking up space that i can clear", "list the cleanup options in nova", "what does nova's storage page let me clean", "show cleanup suggestions",
    "what can i clear from my disk", "how do i free up disk space", "which files can i clean up", "can you list what can be cleaned", "is there anything to clean up",
    "anything i can clean to save space", "what cleanups does storage have", "tell me the available cleanups", "what junk can i remove", "what's cleanable on this machine",
    "how much trash can i clear", "can i clear any caches", "what caches can be cleaned", "are there old logs i can clean", "show me what storage can clean up",
    "give me the list of cleanups", "disk cleanup options", "free up space options", "my disk is full what can i clean", "running out of space what can go",
    "which temporary files can be removed", "what can storage clean for me", "list storage cleanup suggestions", "read out the cleanups",
    "safai ke options batao", "kya kya clean kar sakte hain", "disk mein jagah kaise banaye", "storage mein kya clean ho sakta hai", "kitni jagah khali ho sakti hai",
    "cleanup ki list dikhao", "space bachane ke liye kya hata sakte hain", "storge cleanups", "wat can i clean up", "show me the cleanps", "cleenup options",
    "what clean ups are available")

# ---------------------------------------------------------------- settings
_NAMES = ["theme", "performance", "speech language", "reply language", "voice language", "performance mode", "appearance", "listening language", "answer language", "colours", "theme source"]
_GET_T = ["what's the {v} setting", "check the {v}", "what is the {v} set to", "tell me the {v} setting", "which {v} is on", "show me the current {v}", "read the {v} setting",
          "okay nova what is the {v}", "could you tell me the current {v}", "what {v} am i using right now", "i was wondering what the {v} is set to"]
_GET = [(t.format(v=_NAMES[(i + 3 * j) % len(_NAMES)]), "get_setting", {"name": _NAMES[(i + 3 * j) % len(_NAMES)]})
        for i, t in enumerate(_GET_T) for j in range(4)]
_GET += [("theme setting", "get_setting", {"name": "theme"}), ("get theme", "get_setting", {"name": "theme"}), ("performance setting", "get_setting", {"name": "performance"}),
         ("speech language setting", "get_setting", {"name": "speech language"}), ("reply language setting", "get_setting", {"name": "reply language"}),
         ("theme kya hai abhi", "get_setting", {"name": "theme"}), ("performance mode kaun sa hai", "get_setting", {"name": "performance"}),
         ("speech language kya set hai", "get_setting", {"name": "speech language"}), ("reply language kaun si hai", "get_setting", {"name": "reply language"}),
         ("abhi kaun si theme chal rahi hai", "get_setting", {"name": "theme"}), ("what thme is on", "get_setting", {"name": "theme"}),
         ("wat is the performence mode", "get_setting", {"name": "performance"}), ("which language do you understand", "get_setting", {"name": "speech language"}),
         ("which language are you replying in", "get_setting", {"name": "reply language"}), ("is performance set to full", "get_setting", {"name": "performance"})]

_SET = [
    ("switch the theme to dark", "theme", "dark"), ("set the theme to system", "theme", "system"), ("change the theme to nova", "theme", "nova"),
    ("use the dark theme", "theme", "dark"), ("make the theme dark", "theme", "dark"), ("okay nova turn the theme to system", "theme", "system"),
    ("hey switch to the desktop theme", "theme", "desktop"), ("could you set the theme to nova's own", "theme", "nova's own"), ("change appearance to dark", "appearance", "dark"),
    ("i want the theme to follow the system", "theme", "system"), ("switch the colours to system", "colours", "system"), ("theme dark please", "theme", "dark"),
    ("set the theme to kde", "theme", "kde"), ("change the theme source to system", "theme source", "system"), ("go back to the default theme", "theme", "default"),
    ("put the theme on nova", "theme", "nova"), ("set the theme to own", "theme", "own"),
    ("set performance to efficient", "performance", "efficient"), ("switch performance mode to full", "performance", "full"), ("use battery saver performance", "performance", "battery saver"),
    ("set the performance mode to low power", "performance", "low power"), ("switch to power saving performance", "performance", "power saving"),
    ("make performance full", "performance", "full"), ("change performance to animated", "performance", "animated"), ("i want efficient performance", "performance", "efficient"),
    ("set performance to battery", "performance", "battery"), ("okay nova set the performance to efficient", "performance", "efficient"),
    ("could you switch the performance mode to high", "performance", "high"), ("set performance to low", "performance", "low"),
    ("set the speech language to english", "speech language", "english"), ("change the speech language to both", "speech language", "both"),
    ("listen for hindi", "speech language", "hindi"), ("make the speech language english and hindi", "speech language", "english and hindi"),
    ("set the listening language to hindi", "listening language", "hindi"), ("switch speech language to english", "speech language", "english"),
    ("i speak hindi and english set the speech language to both", "speech language", "both"), ("could you set the language i speak to hindi", "language i speak", "hindi"),
    ("hey change the speech language to hindi", "speech language", "hindi"),
    ("set the reply language to hindi", "reply language", "hindi"), ("change reply language to english", "reply language", "english"),
    ("set your voice language to hindi", "voice language", "hindi"), ("make the answer language english", "answer language", "english"),
    ("switch the reply language to hindi please", "reply language", "hindi"), ("speak to me in hindi set the reply language", "reply language", "hindi"),
    ("change the spoken language to english", "spoken language", "english"), ("set voice language to english", "voice language", "english"),
    ("dark mode on karo", "theme", "dark"), ("theme ko system pe set karo", "theme", "system"), ("performance ko efficient kar do", "performance", "efficient"),
    ("speech language hindi set karo", "speech language", "hindi"), ("reply language english kar do", "reply language", "english"),
    ("theme nova par rakho", "theme", "nova"), ("performance mode full karo", "performance", "full"),
    ("set the thme to dark", "theme", "dark"), ("change performence to efficient", "performance", "efficient"), ("set the speach language to hindi", "speech language", "hindi"),
    ("set the repy language to english", "reply language", "english")]
_SET_ROWS = [(p, "set_setting", {"name": n, "value": v}) for p, n, v in _SET]

# ---------------------------------------------------------------- workspace
_TITLES = ["dentist appointment", "team lunch", "project kickoff", "yoga class", "call with the bank", "parent teacher meeting", "board review", "coffee with anita",
           "movie night", "flight to delhi", "client demo", "haircut", "birthday party", "doctor visit", "code review", "gym session", "interview with rahul", "sprint planning",
           "dinner with mom", "car service", "standup", "design workshop", "budget review", "visa appointment", "cricket practice", "one on one with sam", "pitch rehearsal"]
_WHENS = ["tomorrow at 3pm", "next monday 10 am", "friday evening", "today at 5pm", "tuesday at 9am", "saturday morning", "wednesday at 2:30pm", "thursday afternoon",
          "tomorrow at noon", "sunday at 11am", "monday at 8am", "friday 14:30", "tomorrow morning", "tonight at 8pm", "next friday 4 pm", "saturday at 7pm", "today at 4pm",
          "tomorrow at 6pm", "wednesday evening", "next tuesday at 1pm", "thursday at 10:30am", "tomorrow at 9:30", "monday morning", "sunday evening", "friday at 5pm",
          "tomorrow at 11am", "next wednesday 3 pm"]
_EV_T = ["add {t} to my calendar {w}", "schedule {t} for {w}", "create an event called {t} {w}", "put {t} on my calendar {w}", "okay nova add an event {t} {w}",
         "could you schedule {t} {w}", "i was wondering if you can add {t} to my calendar for {w}", "new calendar event {t} {w}", "block off {w} for {t}",
         "book {t} {w}", "set up {t} {w} on the calendar", "so add {t} {w}", "calendar event {t} {w}", "make an event for {t} {w}", "hey create a calendar event {t} {w}",
         "remember {t} {w} add it to the calendar", "add {t} to the calendar on {w}", "can you put {t} down for {w}", "i have {t} {w} add it to my calendar",
         "schedule an event {t} {w}", "add event {t} {w}", "mark {t} {w} in my calendar"]
_CREATE = []
for i, tpl in enumerate(_EV_T):
    for j in range(2):
        t, w = _TITLES[(i * 2 + j) % len(_TITLES)], _WHENS[(i * 3 + j * 7) % len(_WHENS)]
        _CREATE.append((tpl.format(t=t, w=w), "create_event", {"title": t, "start": w}))
_CREATE += [
    ("add team sync tomorrow at 2pm to 3pm", "create_event", {"title": "team sync", "start": "tomorrow at 2pm", "end": "3pm"}),
    ("schedule a design review friday at 10am until 11am", "create_event", {"title": "design review", "start": "friday at 10am", "end": "11am"}),
    ("create an event workshop monday at 1pm ending at 4pm", "create_event", {"title": "workshop", "start": "monday at 1pm", "end": "4pm"}),
    ("put lunch with sam on my calendar tomorrow at noon till 1pm", "create_event", {"title": "lunch with sam", "start": "tomorrow at noon", "end": "1pm"}),
    ("add an event planning session wednesday at 9am to 10:30am", "create_event", {"title": "planning session", "start": "wednesday at 9am", "end": "10:30am"}),
    ("schedule yoga tomorrow at 7am to 8am", "create_event", {"title": "yoga", "start": "tomorrow at 7am", "end": "8am"}),
    ("add a calendar event training thursday at 2pm until 5pm", "create_event", {"title": "training", "start": "thursday at 2pm", "end": "5pm"}),
    ("add dinner with the team friday at 8pm at the italian place", "create_event", {"title": "dinner with the team", "start": "friday at 8pm", "location": "the italian place"}),
    ("schedule a catch up tomorrow at 4pm in room 3", "create_event", {"title": "catch up", "start": "tomorrow at 4pm", "location": "room 3"}),
    ("create an event client meeting monday at 11am at the head office", "create_event", {"title": "client meeting", "start": "monday at 11am", "location": "the head office"}),
    ("add a calendar event dentist tuesday at 3pm at city clinic", "create_event", {"title": "dentist", "start": "tuesday at 3pm", "location": "city clinic"}),
    ("book football saturday at 5pm at the stadium", "create_event", {"title": "football", "start": "saturday at 5pm", "location": "the stadium"}),
    ("schedule board meeting thursday at 10am to 12pm in the boardroom", "create_event", {"title": "board meeting", "start": "thursday at 10am", "end": "12pm", "location": "the boardroom"}),
    ("kal 3pm ka event add karo tomorrow at 3pm called dentist", "create_event", {"title": "dentist", "start": "tomorrow at 3pm"}),
    ("calendar mein team lunch add karo friday at 1pm", "create_event", {"title": "team lunch", "start": "friday at 1pm"}),
    ("mere calendar me yoga class daalo tomorrow at 7am", "create_event", {"title": "yoga class", "start": "tomorrow at 7am"}),
    ("ek event banao client demo monday at 10am", "create_event", {"title": "client demo", "start": "monday at 10am"}),
    ("event add karo birthday party saturday at 6pm", "create_event", {"title": "birthday party", "start": "saturday at 6pm"}),
    ("schedule a dentist apointment tomorrow at 4pm", "create_event", {"title": "dentist appointment", "start": "tomorrow at 4pm"}),
    ("add an evnt gym friday at 6pm", "create_event", {"title": "gym", "start": "friday at 6pm"}),
    ("creat a calendar event haircut saturday at 11am", "create_event", {"title": "haircut", "start": "saturday at 11am"})]

_EVENTS = ["dentist appointment", "team lunch", "project kickoff", "yoga class", "board review", "coffee with anita", "movie night", "client demo", "haircut", "birthday party",
           "doctor visit", "code review", "gym session", "interview with rahul", "sprint planning", "dinner with mom", "car service", "design workshop", "budget review",
           "visa appointment", "pitch rehearsal", "weekly sync", "town hall", "language class"]
_DEL_EV = ["delete the {t} event", "remove {t} from my calendar", "cancel the {t} event", "okay nova delete {t} from the calendar", "could you cancel {t} on my calendar",
           "i was wondering if you can remove the {t} event", "take {t} off my calendar", "cancel {t}", "delete event {t}", "clear {t} from my schedule",
           "get rid of the {t} event", "so cancel the event {t}", "remove the calendar event {t}", "hey delete my {t} event", "unschedule {t}", "drop {t} from the calendar",
           "scrap the {t} event in my calendar", "i can't make {t} delete it from the calendar", "please remove {t} from my schedule", "calendar event {t} delete"]
_DELETE_EV = [(tpl.format(t=_EVENTS[(i * 5 + j * 11) % len(_EVENTS)]), "delete_event", {"title": _EVENTS[(i * 5 + j * 11) % len(_EVENTS)]})
              for i, tpl in enumerate(_DEL_EV) for j in range(2)]
_DELETE_EV += [("calendar se board review hata do", "delete_event", {"title": "board review"}), ("team lunch ka event delete karo", "delete_event", {"title": "team lunch"}),
               ("client demo event cancel kar do", "delete_event", {"title": "client demo"}), ("mere calendar se yoga class hatao", "delete_event", {"title": "yoga class"}),
               ("haircut wala event hata do calendar se", "delete_event", {"title": "haircut"}), ("cancle the dentist appointment event", "delete_event", {"title": "dentist appointment"}),
               ("remvoe the movie night event", "delete_event", {"title": "movie night"}), ("delete the birthday paty event", "delete_event", {"title": "birthday paty"})]

_TASKS = ["buy groceries", "pay electricity bill", "send invoice", "book train tickets", "renew passport", "call the plumber", "finish report", "water the plants",
          "email the landlord", "submit timesheet", "clean the garage", "order a birthday gift", "fix the bug", "take out the trash", "update resume", "return library books",
          "reply to hr", "backup laptop", "pick up dry cleaning", "schedule dentist", "file taxes", "call dad", "write blog post", "review pull request"]
_DONE_T = ["mark {t} as done", "complete the task {t}", "i finished {t} mark it complete", "tick off {t}", "okay nova mark the task {t} done", "could you check off {t}",
           "i was wondering if you can mark {t} as completed", "set the task {t} to done", "cross {t} off my list", "{t} is done mark it", "finish the task {t}",
           "task {t} is complete", "so mark {t} as finished", "hey tick off the task {t}", "mark my {t} task as done", "i've done {t} update the task",
           "check {t} off my tasks", "please complete {t}", "mark task {t} complete", "done with {t} tick it off the list"]
_COMPLETE = [(tpl.format(t=_TASKS[(i * 7 + j * 5) % len(_TASKS)]), "complete_task", {"title": _TASKS[(i * 7 + j * 5) % len(_TASKS)]})
             for i, tpl in enumerate(_DONE_T) for j in range(2)]
_COMPLETE += [("send invoice wala task done kar do", "complete_task", {"title": "send invoice"}), ("task pay electricity bill complete karo", "complete_task", {"title": "pay electricity bill"}),
              ("buy groceries ho gaya task done karo", "complete_task", {"title": "buy groceries"}), ("fix the bug task khatam mark karo", "complete_task", {"title": "fix the bug"}),
              ("mark the taks call dad as done", "complete_task", {"title": "call dad"}), ("complet the task file taxes", "complete_task", {"title": "file taxes"}),
              ("renew passport task ho gaya", "complete_task", {"title": "renew passport"}), ("tik off update resume", "complete_task", {"title": "update resume"})]

_DEL_T = ["delete the task {t}", "remove the task {t}", "okay nova delete task {t}", "could you delete my {t} task", "i was wondering if you can remove {t} from my tasks",
          "get rid of the {t} task", "take {t} off my to do list", "scrap the task {t}", "so delete {t} from my tasks", "hey remove the task {t} from my list",
          "i don't need {t} anymore delete the task", "erase the task {t}", "delete {t} from my task list", "clear the task {t}", "trash the {t} task",
          "please remove task {t}", "drop the task {t}", "task {t} delete it", "wipe the {t} task off my list", "cancel the task {t} and delete it"]
_DELETE_TASK = [(tpl.format(t=_TASKS[(i * 3 + j * 13) % len(_TASKS)]), "delete_task", {"title": _TASKS[(i * 3 + j * 13) % len(_TASKS)]})
                for i, tpl in enumerate(_DEL_T) for j in range(2)]
_DELETE_TASK += [("send invoice wala task delete karo", "delete_task", {"title": "send invoice"}), ("task water the plants hata do", "delete_task", {"title": "water the plants"}),
                 ("mere tasks se call dad hata do", "delete_task", {"title": "call dad"}), ("buy groceries ka task delete kar do", "delete_task", {"title": "buy groceries"}),
                 ("delte the task fix the bug", "delete_task", {"title": "fix the bug"}), ("remov the task file taxes", "delete_task", {"title": "file taxes"}),
                 ("update resume task mita do", "delete_task", {"title": "update resume"}), ("delete the tsk renew passport", "delete_task", {"title": "renew passport"})]

_PEOPLE = ["anita", "rohan", "meera", "vikram", "dr sharma", "my boss", "arjun", "kavita", "john", "mrs gupta", "deepak", "pooja", "uncle raj", "sam", "lakshmi", "ishaan",
           "my landlord", "the plumber", "sunil", "nisha", "priyanka", "mike", "grandma", "kabir"]
_CONTACT_T = ["find {p} in my contacts", "what's {p}'s phone number", "what is {p}'s email address", "look up {p}", "okay nova find the contact {p}", "could you look up {p} in my contacts",
              "i was wondering what {p}'s number is", "get me {p}'s contact details", "do i have {p} in my contacts", "show me the contact {p}", "search contacts for {p}",
              "what's the email for {p}", "contact info for {p}", "who is {p} in my contacts", "pull up {p}'s contact", "hey what's {p}'s number", "tell me {p}'s email",
              "find the phone number of {p}", "can you find {p}'s details", "lookup contact {p}", "i need {p}'s number", "give me the email of {p}"]
_CONTACT = [(tpl.format(p=_PEOPLE[(i + j * 11) % len(_PEOPLE)]), "find_contact", {"name": _PEOPLE[(i + j * 11) % len(_PEOPLE)]})
            for i, tpl in enumerate(_CONTACT_T) for j in range(2)]
_CONTACT += [("rohan ka number batao", "find_contact", {"name": "rohan"}), ("meera ka email kya hai", "find_contact", {"name": "meera"}), ("contacts mein anita dhundo", "find_contact", {"name": "anita"}),
             ("vikram ka phone number do", "find_contact", {"name": "vikram"}), ("kavita ki details dikhao contacts se", "find_contact", {"name": "kavita"}),
             ("find the contcat arjun", "find_contact", {"name": "arjun"}), ("whats deepaks numbr", "find_contact", {"name": "deepak"}), ("look up pooja's emial", "find_contact", {"name": "pooja"})]

# ---------------------------------------------------------------- navigation
_PAGES = ["home", "notes", "projects", "docker", "workflows", "mail", "workspace", "web apps", "meeting", "music", "storage", "assistant", "settings",
          "dashboard", "calendar", "tasks", "contacts", "email", "inbox", "webapps", "meetings", "player", "preferences", "containers", "voice assistant"]
_NAV_T = ["open the {p} section", "go to {p} in nova", "take me to the {p} page", "show me the {p} page", "switch to the {p} section", "bring up {p} in nova",
          "okay nova open {p}", "hey go to the {p} page", "could you open the {p} section in nova", "i was wondering if you can take me to {p}", "navigate to {p}",
          "nova open {p}", "jump to the {p} section", "let's go to {p}", "open nova's {p} page", "show the {p} section", "i want to see the {p} page", "bring me to {p}",
          "so open the {p} page in nova", "pull up the {p} section", "go to the {p} tab in nova", "switch nova to {p}"]
_NAV = []
for i, tpl in enumerate(_NAV_T):
    for j in range(2):
        p = _PAGES[(i * 2 + j * 7) % len(_PAGES)]
        _NAV.append((tpl.format(p=p), "open_section", {"name": p}))
_NAV += [("notes section kholo", "open_section", {"name": "notes"}), ("meeting page pe jao", "open_section", {"name": "meeting"}), ("nova mein music section kholo", "open_section", {"name": "music"}),
         ("storage page dikhao", "open_section", {"name": "storage"}), ("docker wala section kholo", "open_section", {"name": "docker"}), ("projects page kholo nova mein", "open_section", {"name": "projects"}),
         ("mail section pe le chalo", "open_section", {"name": "mail"}), ("workspace page khol do", "open_section", {"name": "workspace"}), ("home pe jao", "open_section", {"name": "home"}),
         ("open the setings section", "open_section", {"name": "settings"}), ("go to the wokflows page", "open_section", {"name": "workflows"}), ("open the musik section", "open_section", {"name": "music"}),
         ("take me to the asistant page", "open_section", {"name": "assistant"})]

EXAMPLES_B: list = (_START + _STOP + _PAUSE + _RESUME + _ADD_NOTE + _STATUS + _LAST + _NOW + _MUSIC_ROWS + _STORAGE + _GET + _SET_ROWS
                    + _CREATE + _DELETE_EV + _COMPLETE + _DELETE_TASK + _CONTACT + _NAV)
