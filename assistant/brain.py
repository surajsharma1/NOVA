"""One place that wires the assistant together, so the app, the terminal mode and the tests all get the same thing."""
from assistant.actions import Actions
from assistant.agent import Agent
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant import gemma
from assistant.screen import ScreenGuide
from assistant.services import default_services
from assistant.tools import Toolbox
from assistant.windows import WindowManager


def make_agent(answerer, tools, enabled=lambda: True):
    """The agent's model is Nova's own fine-tuned FunctionGemma when it is installed (NOVA_BRAIN=api to refuse it), with the AI provider behind it for
    open-ended questions and anything it cannot do; otherwise the AI provider alone, as before; with neither there is no agent."""
    if gemma.available():
        return Agent(gemma.GemmaBrain(fallback=answerer, enabled=enabled), tools)
    return Agent(answerer, tools) if answerer is not None else None


def build_brain(answerer=None, index=None, show_nova=None, hide_nova=None, windows=None, webapps=None, webapp_host=None, show_panel=None, services=None, mark_screen=None, screen_info=None, sections=None) -> Assistant:
    """Rules for the common things, tools for everything, and (when an AI provider is set up) the agent for the rest."""
    index = index or AppIndex.scan()
    services = default_services() if services is None else services          # calendar, mail, notes, reminders; {} = none
    actions = Actions(index, show_nova=show_nova, hide_nova=hide_nova, webapps=webapps, webapp_host=webapp_host, show_panel=show_panel,
                      office=services.get("office"), memory=services.get("memory"), reminders=services.get("reminders"), screen=ScreenGuide(mark=mark_screen))
    tools = Toolbox(actions, windows=windows or WindowManager(index=index), screen_info=screen_info, sections=sections or services.get("sections"))     # NOVA's own pages (None: not inside the app)
    settings = services.get("settings")
    use_nova_model = (lambda: settings.get("assistant_brain") != "provider") if settings is not None else (lambda: True)      # Assistant settings: Nova model first, or the AI provider alone
    return Assistant(actions, answerer=answerer, tools=tools, agent=make_agent(answerer, tools, use_nova_model), semantic=services.get("semantic"))
