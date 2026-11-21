"""NOVA voice assistant ("Hey Nova"): wake phrase -> speech-to-text -> intent -> safe action.

Kept separate from `core/` while it is being tested; once its accuracy is proven it plugs into the main app through
`Assistant.handle(text)` alone."""
