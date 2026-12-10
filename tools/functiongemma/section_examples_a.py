"""Extra training phrasings (batch A) for the notes, projects, docker and workflows tools.

    from section_examples_a import EXAMPLES_A      # list[(user phrase, tool name, args)]

Same shape and rules as section_examples.EXAMPLES; none of these phrases repeats one there. Template rows are expanded deterministically at import time
({t} = a title / name drawn from a pool), so the list is identical on every run."""


def _expand(tool, templates, pool, build, reps=1):
    """Each template is filled with `reps` different pool entries (stepped so neighbours differ)."""
    rows = []
    for i, tpl in enumerate(templates):
        for r in range(reps):
            v = pool[(i * 3 + r * 7 + r) % len(pool)]
            rows.append((tpl.format(**v), tool, build(v)))
    return rows


def _bare(tool, *phrases):
    return [(p, tool, {}) for p in phrases]


def _pool(key, *values):
    return [{key: v} for v in values]


def _pairs(*pairs):
    return [{"t": t, "c": c} for t, c in pairs]


NOTE_TITLES = _pool("t", "shopping list", "gym plan", "book ideas", "meeting minutes", "trip to goa", "recipes", "college work", "startup ideas", "car service",
                    "weekly review", "movie list", "groceries", "project 2 plan", "wifi details", "birthday party", "q3 goals", "interview questions",
                    "daily journal", "blog draft", "rent", "exam prep", "diet chart", "gift ideas", "todo")
NOTE_PAIRS = _pairs(("shopping list", "oat milk and bananas"), ("gym plan", "leg day on thursday"), ("book ideas", "a thriller set in mumbai"), ("meeting minutes", "launch date is march 12"),
                    ("trip to goa", "book the hotel by monday"), ("recipes", "two cups of rice and one cup of dal"), ("college work", "submit the assignment by friday"),
                    ("startup ideas", "an app for local tiffin services"), ("car service", "oil change at 10000 kilometres"), ("weekly review", "finished the api and fixed three bugs"),
                    ("movie list", "inception and interstellar"), ("groceries", "tomatoes onions and curd"), ("project 2 plan", "write the report and record a demo"),
                    ("wifi details", "router is in the hallway"), ("birthday party", "order a chocolate cake for 20 people"), ("q3 goals", "grow the newsletter to 5000 readers"),
                    ("interview questions", "ask about team size and on call"), ("daily journal", "felt productive today"), ("blog draft", "intro about local first apps"),
                    ("rent", "pay 15000 on the 5th"), ("exam prep", "revise chapters 4 to 7"), ("diet chart", "no sugar this week"), ("gift ideas", "headphones for riya"), ("todo", "call the plumber"))
PROJECTS = _pool("p", "nova", "portfolio website", "blog engine", "api gateway", "todo-app", "ml-playground", "client dashboard", "react native app", "inventory manager",
                 "chat bot v2", "my-site", "data pipeline", "weather app", "game engine", "expense tracker", "landing page", "backend", "scraper")
CONTAINERS = _pool("c", "web", "db", "redis", "nginx", "api", "postgres", "worker", "mongo", "rabbitmq", "my-app", "web-1", "frontend", "backend", "grafana", "mysql",
                   "kafka", "traefik", "pg-data")
WORKFLOWS = _pool("w", "morning setup", "deploy", "backup", "start work", "dev environment", "cleanup", "prepare for a meeting", "weekly report", "focus mode",
                  "night shutdown", "launch day", "build and test", "study session", "release prep", "client demo", "sync files")
LINES = [{"c": c, "n": n} for c, n in (("web", 10), ("api", 20), ("redis", 30), ("nginx", 100), ("db", 15), ("worker", 200), ("postgres", 25), ("my-app", 40), ("frontend", 150),
                                      ("kafka", 5), ("mysql", 60), ("backend", 80))]

# ---------------------------------------------------------------- notes
_LIST_NOTES = _bare(
    "list_notes", "notes", "my notes please", "can you show me my notes", "i'd like to see all my notes", "what notes have i saved", "tell me what notes i have", "show me everything i've written down",
    "open my notes and list them", "list all notes", "give me my notes", "hey nova list my notes", "okay nova what notes do i have", "so which notes are there", "i was wondering if you can list my notes",
    "could you tell me how many notes i have", "count my notes", "what's the latest note i made", "read me the list of my notes", "list the notes i created", "show the newest notes", "notes list",
    "any notes saved", "are there any notes in nova", "mere saare notes batao", "mere notes ki list dikhao", "kitne notes hain mere", "notes dikha do", "meri notes dikhao", "mujhe mere notes bataiye",
    "list my notez", "shwo my notes", "what do my notes look like", "run through my notes", "pull up all my notes", "display my notes", "notes kya kya hain", "what notes are saved right now")
_NOTE_QUERIES = _pool("q", "recipes", "gym", "invoice", "meeting", "python", "birthday", "rent", "trip", "ideas", "taxes", "exam", "goa", "client", "deadline", "milk")
_LIST_NOTES += _expand("list_notes", (
    "find notes about {q}", "search my notes for {q}", "show me notes that mention {q}", "do i have any notes on {q}", "list notes containing {q}", "which notes have {q} in them",
    "notes about {q}", "{q} wale notes dikhao", "{q} ke notes dhundo", "look through my notes for {q}", "any notes mentioning {q}", "what notes do i have about {q}",
    "hey nova find my notes on {q}", "serch my notes for {q}", "could you look up my notes about {q}", "i need the notes that talk about {q}"), _NOTE_QUERIES, lambda v: {"query": v["q"]})

_READ_NOTE = _expand("read_note", (
    "read my {t} note", "open the {t} note", "what does the {t} note say", "read out the note {t}", "show me the {t} note", "can you read me my {t} note",
    "i was wondering if you can read the {t} note", "hey nova read the {t} note", "so what's in the {t} note", "pull up my note called {t}", "tell me what i wrote in {t}",
    "{t} note padh ke sunao", "mujhe {t} note padhna hai", "{t} wala note dikhao", "read note {t}", "okay nova open my {t} note and read it", "what is written in the note named {t}",
    "give me the contents of the {t} note", "redd the {t} note", "whats in the {t} not", "i need to hear my {t} note", "display the note {t}", "check my {t} note", "read me what's in {t}"),
    NOTE_TITLES, lambda v: {"title": v["t"]}, reps=2)

_CREATE_NOTE = _expand("create_note", (
    "create a note called {t} with {c}", "make a note titled {t} saying {c}", "note down {c} in a new note called {t}", "could you create a note named {t} that says {c}",
    "hey nova make a new note called {t} and write {c} in it", "i want to save a note called {t} with the text {c}", "add a new note {t} saying {c}", "start a note called {t} with {c}",
    "{t} naam ka note banao jisme {c} likho", "ek naya note banao {t} title ke saath {c}", "creat a note named {t} with {c}", "so create a note called {t} and put {c} in it",
    "please make a note {t} containing {c}", "write a new note titled {t} and say {c}", "i need a note called {t} with {c} in it", "okay nova new note named {t} with {c}"),
    NOTE_PAIRS, lambda v: {"title": v["t"], "content": v["c"]}, reps=2)
_CREATE_NOTE += _expand("create_note", (
    "create a note called {t}", "make a new empty note named {t}", "new note called {t}", "start a blank note titled {t}", "could you make a note called {t}", "i'd like a new note named {t}",
    "create a note titled {t}", "naya note banao {t} naam se", "{t} naam ka ek note banao", "mere liye ek note banao called {t}", "add a note called {t}", "open a new note called {t}",
    "creat a new note called {t}", "hey nova start a note called {t}", "i want to make a note about {t}"), NOTE_TITLES, lambda v: {"title": v["t"]})

_APPEND = _expand("append_to_note", (
    "add {c} to my {t} note", "append {c} to the {t} note", "put {c} in the {t} note", "add a line saying {c} to the {t} note", "write {c} at the bottom of my {t} note",
    "could you add {c} to the {t} note", "i was wondering if you can add {c} to my {t} note", "hey nova add {c} to the {t} note", "insert {c} into the {t} note", "tack {c} onto the {t} note",
    "in my {t} note add {c}", "{t} note mein {c} jodo", "{t} note me {c} likh do", "mere {t} note mein {c} add kar do", "update the {t} note with {c}", "ad {c} to the {t} note",
    "jot {c} down in the {t} note", "add one more item {c} to the {t} note", "append to the {t} note {c}", "please put {c} on my {t} note", "okay nova add {c} to my {t} note", "also add {c} to the {t} note", "stick {c} at the end of the {t} note", "add {c} to {t} note"),
    NOTE_PAIRS, lambda v: {"title": v["t"], "content": v["c"]}, reps=2)

_PIN_NOTE = _expand("pin_note", (
    "pin the {t} note", "pin my {t} note to the top", "please pin the {t} note", "could you pin my {t} note", "keep the {t} note pinned", "stick the {t} note at the top", "pin note {t}",
    "hey nova pin the {t} note", "make the {t} note a pinned note", "{t} note ko pin kar do", "{t} note ko upar pin karo", "mark the {t} note as pinned", "i want the {t} note at the top pin it",
    "pinn the {t} note", "move the {t} note to the top of my notes"), NOTE_TITLES, lambda v: {"title": v["t"]}, reps=2)
_PIN_NOTE += _expand("pin_note", (
    "unpin the {t} note", "unpin my {t} note", "please unpin the {t} note", "take the {t} note off the top", "remove the pin from the {t} note", "unpin note {t}", "{t} note ko unpin karo",
    "{t} note se pin hata do", "i don't want the {t} note pinned anymore", "stop keeping the {t} note on top", "un pin the {t} note", "could you unpin the {t} note", "hey nova unpin my {t} note",
    "unpinn the {t} note", "unstick the {t} note from the top", "make the {t} note not pinned"), NOTE_TITLES, lambda v: {"title": v["t"], "pinned": False})

_DELETE_NOTE = _expand("delete_note", (
    "delete the {t} note", "delete my {t} note", "remove the {t} note", "please delete the note called {t}", "could you delete my {t} note", "get rid of the {t} note", "trash the {t} note",
    "erase the note named {t}", "hey nova delete the {t} note", "i want to delete my {t} note", "wipe the {t} note", "drop the {t} note", "delete note {t}", "{t} note delete kar do",
    "{t} note hata do", "mera {t} wala note mita do", "{t} note ko delete karo", "remove note {t} from my notes", "delte the {t} note", "i no longer need the {t} note please remove it",
    "toss the {t} note", "delete the note about {t}", "so delete my {t} note"), NOTE_TITLES, lambda v: {"title": v["t"]}, reps=2)

# ---------------------------------------------------------------- projects
_LIST_PROJECTS = _bare(
    "list_projects", "projects", "show projects", "what are my projects", "can you list my projects", "i'd like to see my projects", "hey nova what projects do i have", "okay nova list projects",
    "tell me the names of my projects", "what projects have i added", "list all projects", "which projects are saved in nova", "give me my projects", "display my projects", "do i have any projects",
    "count my projects", "i was wondering if you can show me my projects", "so what projects are there", "pull up my project list", "which project should i work on show me the list",
    "show me what projects are pinned", "read out my projects", "what's in my projects page", "projects list", "mere sabhi projects dikhao", "projects ki list batao", "mere paas kaun kaun se projects hain",
    "kitne projects hain mere", "projects dikha do", "mujhe mere projects batao", "list my projets", "shwo my projects", "projectss list", "what projects am i tracking", "name my projects",
    "enumerate my saved projects", "which projects do i have set up", "give me the list of projects please", "all my projects", "what have i got in projects", "show me my project list", "which projects can i start", "projects mein kya kya hai", "list out the projects i saved", "tell me my project names", "projects batao", "what projects exist")

_START_PROJECT = _expand("start_project", (
    "start the {p} project", "start my {p} project", "launch {p} project", "open the {p} project", "run the {p} project", "fire up the {p} project", "could you start the {p} project",
    "i was wondering if you can start my {p} project", "hey nova start the {p} project", "okay lets work on {p} start the project", "boot up the {p} project", "begin my {p} project",
    "get the {p} project going", "{p} project start karo", "{p} project chalu kar do", "{p} project shuru karo", "mera {p} project kholo", "start up the project called {p}",
    "launch project {p}", "spin up my {p} project", "strat the {p} project", "please open my project {p} and run it", "kick off the {p} project", "set up the {p} workspace by starting the project",
    "bring up my {p} project"), PROJECTS, lambda v: {"name": v["p"]}, reps=2)

_PIN_PROJECT = _expand("pin_project", (
    "pin the {p} project", "pin my {p} project to the top", "please pin the {p} project", "could you pin the {p} project", "keep the {p} project pinned", "stick the {p} project at the top",
    "pin project {p}", "hey nova pin my {p} project", "mark the {p} project as pinned", "{p} project ko pin kar do", "{p} project ko upar pin karo", "i want the {p} project on top pin it",
    "pinn the {p} project", "move the {p} project to the top of my projects", "favourite the {p} project"), PROJECTS, lambda v: {"name": v["p"]}, reps=2)
_PIN_PROJECT += _expand("pin_project", (
    "unpin the {p} project", "unpin my {p} project", "please unpin the {p} project", "take the {p} project off the top", "remove the pin from the {p} project", "unpin project {p}",
    "{p} project ko unpin karo", "{p} project se pin hata do", "i don't want the {p} project pinned anymore", "stop keeping the {p} project on top", "un pin the {p} project",
    "could you unpin the {p} project", "hey nova unpin my {p} project", "unpinn the {p} project", "make the {p} project not pinned"), PROJECTS, lambda v: {"name": v["p"], "pinned": False})

# ---------------------------------------------------------------- docker
_LIST_CONTAINERS = _bare(
    "list_containers", "docker ps", "containers", "running containers", "which docker containers are running right now", "what containers are up", "can you list the running containers",
    "hey nova what containers are running", "tell me what's running in docker", "show me the containers that are up", "any containers running", "how many containers are running",
    "are my containers up", "what is docker running at the moment", "list running docker containers", "okay nova show running containers", "so what's up in docker", "i was wondering if you can show my running containers",
    "give me a list of running containers", "which containers are active", "docker mein kya chal raha hai", "kaun se containers chal rahe hain abhi", "running containers dikhao", "containers ki list batao",
    "docker ps dikhao", "list my docker containrs", "wich containers are runing", "docker contianers", "what's currently running in my docker", "check running containers")
_LIST_CONTAINERS += [(p, "list_containers", {"show_all": True}) for p in (
    "docker ps -a", "show every container including stopped ones", "list all docker containers", "all containers", "show me all the containers even the exited ones", "which containers exist",
    "list every container i have", "show stopped containers too", "what containers do i have in total", "hey nova show all containers", "can you list all my containers running or not",
    "give me the full container list", "how many containers do i have in total", "which containers are not running", "which containers have exited", "sab containers dikhao",
    "saare containers ki list batao", "band containers bhi dikhao", "all docker containrs", "show me every docker container on this machine", "show exited containers as well",
    "list containers including the stopped ones", "i want to see all containers", "do i have any stopped containers")]

_LOGS = _expand("container_logs", (
    "logs {c}", "docker logs {c}", "show me the {c} logs", "show the logs of the {c} container", "what is {c} saying", "get the {c} container logs", "check {c}'s logs",
    "could you show me the logs for {c}", "hey nova pull up the logs of {c}", "{c} container ke logs dikhao", "{c} ke logs batao", "{c} ka log dikhao", "see what the {c} container printed",
    "view logs from {c}", "lgos for {c}", "read me the output of the {c} container", "why is {c} failing show me its logs", "tail the {c} container", "any errors in {c} logs",
    "okay nova open the logs for {c}", "i want to see what the {c} container is printing", "display the log of container {c}"), CONTAINERS, lambda v: {"name": v["c"]}, reps=2)
_LOGS += _expand("container_logs", (
    "show the last {n} lines of {c} logs", "tail {n} lines from the {c} container", "{c} logs last {n} lines", "give me {n} lines of logs from {c}", "last {n} log lines of {c} container",
    "{c} ke last {n} lines of logs dikhao", "show {n} lines of the {c} container's log", "docker logs {c} tail {n}", "the final {n} lines printed by {c}", "just the last {n} lines of the {c} logs please",
    "hey nova get {n} lines from the {c} logs", "show me {n} lines of {c} output"), LINES, lambda v: {"name": v["c"], "lines": v["n"]}, reps=2)

_ACT = lambda action: (lambda v: {"action": action, "name": v["c"]})   # noqa: E731
_ACTION = _expand("container_action", (
    "start the {c} container", "start container {c}", "spin up the {c} container", "bring up {c} container", "docker start {c}", "boot the {c} container", "fire up the {c} container",
    "could you start the {c} container", "hey nova start the container {c}", "{c} container chalu karo", "{c} container start kar do", "{c} container shuru karo", "turn on the {c} container",
    "start the {c} container please", "bring the {c} container back up", "startt the {c} container", "okay nova start {c} container", "i need the {c} container running again start it"),
    CONTAINERS, _ACT("start"), reps=1)
_ACTION += _expand("container_action", (
    "stop the {c} container", "stop container {c}", "docker stop {c}", "shut down the {c} container", "kill the {c} container", "bring down the {c} container", "turn off the {c} container",
    "halt the {c} container", "please stop the {c} container", "{c} container band karo", "{c} container rok do", "could you stop the {c} container", "hey nova stop the container {c}",
    "take down the {c} container", "stp the {c} container", "i don't need the {c} container running stop it", "{c} container ko stop karo", "shut the {c} container"),
    CONTAINERS, _ACT("stop"), reps=1)
_ACTION += _expand("container_action", (
    "restart the {c} container", "restart container {c}", "docker restart {c}", "reboot the {c} container", "bounce the {c} container", "please restart the {c} container",
    "{c} container ka restart karo", "{c} container ko dobara chalao", "{c} container reboot kar do", "could you restart the {c} container", "hey nova restart the container {c}",
    "the {c} container is stuck restart it", "resart the {c} container", "cycle the {c} container", "restart the {c} container it stopped responding", "okay nova restart {c} container",
    "give the {c} container a restart", "{c} container ko restart kar do"), CONTAINERS, _ACT("restart"), reps=1)

_PRUNE = [(p, "prune_docker", {"what": "containers"}) for p in (
    "remove all stopped containers", "delete the stopped containers", "docker container prune", "clean out exited containers", "prune my docker containers", "get rid of stopped containers",
    "could you remove the stopped containers", "hey nova clean up stopped containers", "clear all the exited containers", "remove old docker containers", "free up space by removing stopped containers",
    "wipe the stopped containers", "please prune stopped containers", "i want to delete all the exited containers", "stopped containers hata do", "band containers delete karo",
    "exited containers saaf kar do", "docker ke purane containers hatao", "prune the stopped containrs", "tidy up the stopped containers", "throw away containers that aren't running",
    "clean up docker containers", "remove dead containers")] + \
    [(p, "prune_docker", {"what": "images"}) for p in (
    "remove unused images", "docker image prune", "prune my docker images", "delete unused docker images", "clean up unused images", "get rid of the images nothing uses",
    "could you remove unused docker images", "hey nova clean up my docker images", "free up disk space by deleting unused images", "wipe unused docker images", "please prune unused images",
    "i want to delete all the unused images", "unused images saaf kar do", "docker ke purane images hatao", "bekaar images delete karo", "prune the unused imges", "clear out old docker images",
    "remove images that no container is using", "throw away the images i'm not using", "clean docker images", "delete orphaned docker images", "docker images prune karo")]

# ---------------------------------------------------------------- workflows
_LIST_WORKFLOWS = _bare(
    "list_workflows", "workflows", "list workflows", "what are my workflows", "can you list my workflows", "i'd like to see my workflows", "hey nova what workflows do i have", "okay nova list workflows",
    "tell me the names of my workflows", "what workflows have i saved", "list all workflows", "which workflows are in nova", "give me my workflows", "display my workflows", "do i have any workflows",
    "count my workflows", "i was wondering if you can show me my workflows", "so which workflows are there", "pull up my workflow list", "what workflows can i run", "show me my saved workflows",
    "read out my workflows", "what's on my workflows page", "workflows list", "mere sabhi workflows dikhao", "workflows ki list batao", "mere paas kaun kaun se workflows hain", "kitne workflows hain mere",
    "workflows dikha do", "mujhe mere workflows batao", "list the workflos", "shwo my workflows", "which automations have i saved", "what sequences of steps do i have saved", "name my workflows",
    "what workflows are available to run", "show me the workflows i made", "give me the list of workflows please", "all my workflows", "what do i have in workflows", "show me my workflow list", "which workflows can i run", "workflows mein kya kya hai", "list out the workflows i saved", "tell me my workflow names", "workflows batao", "what workflows exist")

_RUN_WORKFLOW = _expand("run_workflow", (
    "run the {w} workflow", "run workflow {w}", "start the {w} workflow", "execute my {w} workflow", "trigger {w} workflow", "kick off the {w} workflow", "launch the {w} workflow",
    "could you run the {w} workflow", "hey nova run the {w} workflow", "i was wondering if you can run my {w} workflow", "play the {w} workflow", "fire the {w} workflow", "{w} workflow chalao",
    "{w} workflow run karo", "{w} workflow shuru karo", "mera {w} workflow chala do", "run my workflow called {w}", "go ahead and run the {w} workflow", "do the {w} workflow", "rn the {w} workflow",
    "please start my {w} workflow", "activate the {w} workflow", "begin the {w} workflow", "okay nova run workflow {w}"), WORKFLOWS, lambda v: {"name": v["w"]}, reps=2)

_STATUS = _bare(
    "workflow_status", "workflow status please", "status of the workflow", "how is my workflow going", "is my workflow still running", "is the workflow finished", "did my workflow finish",
    "how did the workflow go", "how did the last workflow end", "what's the workflow doing", "hey nova how's the workflow", "okay nova is the workflow done", "can you check the workflow status",
    "i was wondering if the workflow has finished", "tell me the status of the running workflow", "has my workflow completed", "did the workflow succeed", "did the workflow fail", "what happened to the workflow",
    "is anything still running in workflows", "which step is the workflow on", "progress of the workflow", "how far along is the workflow", "workflow progress", "workflow chal raha hai kya",
    "workflow ka kya hua", "workflow complete hua kya", "workflow kaisa chal raha hai", "workflow ki progress batao", "workflow pura hua", "workflow stautus", "is teh workflow done",
    "check how the last workflow run went", "what was the result of the last workflow", "did the last workflow run okay", "give me an update on the workflow", "where is the workflow at",
    "is the workflow running right now", "report on my workflow", "latest workflow run status", "how is the automation going", "is my workflow stuck", "tell me about the workflow run", "workflow abhi chal raha hai kya", "kya workflow khatam ho gaya", "any news on the workflow", "workflow done or not")

_STOP = _bare(
    "stop_workflow", "stop workflow", "stop the running workflow now", "cancel my workflow", "cancel the workflow", "abort my workflow", "terminate the workflow", "end the workflow", "please stop the workflow",
    "could you stop the workflow", "hey nova stop the workflow", "okay nova cancel the workflow", "i was wondering if you can stop my workflow", "interrupt the workflow", "halt my workflow",
    "stop running the workflow", "the workflow is stuck stop it", "kill my workflow", "shut down the workflow", "stop the automation", "stop the workflow run", "workflow stop karo",
    "workflow ko rok do", "workflow cancel karo", "workflow band kar do", "workflow ko band karo", "mera workflow rok do", "workflow ko abort karo", "stpo the workflow", "cancle the workflow",
    "i changed my mind stop the workflow", "enough stop the workflow", "stop whatever workflow is running", "end the current workflow run", "stop the workflow, it's taking forever".replace(",", ""),
    "cancel the workflow that's running", "pause and cancel the workflow", "quit the workflow", "stop my running workflow please", "make the workflow stop", "call off the workflow", "workflow ko ruko", "stop that workflow", "turn off the running workflow", "get that workflow to stop", "stop it the workflow", "workflow roko")

_ALL = (_LIST_NOTES + _READ_NOTE + _CREATE_NOTE + _APPEND + _PIN_NOTE + _DELETE_NOTE + _LIST_PROJECTS + _START_PROJECT + _PIN_PROJECT + _LIST_CONTAINERS + _LOGS + _ACTION + _PRUNE
        + _LIST_WORKFLOWS + _RUN_WORKFLOW + _STATUS + _STOP)

_seen: set = set()
EXAMPLES_A: list = []
for _row in _ALL:
    if _row[0].lower() not in _seen:
        _seen.add(_row[0].lower())
        EXAMPLES_A.append(_row)
