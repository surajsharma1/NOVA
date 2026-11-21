"""One place that wires the assistant together, so the app, the terminal mode and the tests all get the same thing."""
from assistant.actions import Actions
from assistant.agent import Agent
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant.tools import Toolbox
from assistant.windows import WindowManager


def build_brain(answerer=None, index=None, show_nova=None, hide_nova=None, windows=None, webapps=None, webapp_host=None, show_panel=None) -> Assistant:
    """Rules for the common things, tools for everything, and (when an AI provider is set up) the agent for the rest."""
    index = index or AppIndex.scan()
    actions = Actions(index, show_nova=show_nova, hide_nova=hide_nova, webapps=webapps, webapp_host=webapp_host, show_panel=show_panel)
    tools = Toolbox(actions, windows=windows or WindowManager(index=index))
    return Assistant(actions, answerer=answerer, tools=tools, agent=Agent(answerer, tools) if answerer is not None else None)
