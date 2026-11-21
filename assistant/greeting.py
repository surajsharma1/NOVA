"""What Nova says when she is called: a greeting for the time of day, then an offer to help. Spoken and shown in the chat panel."""
import random
import time

PROMPTS = ("How can I help you today?", "What can I do for you today?", "How may I help you today?")
ALREADY_LISTENING = ("Yes, I'm listening.", "I'm here. What do you need?", "Go ahead, I'm listening.")


def part_of_day(hour: int) -> str:
    """Good morning (05-11), Good afternoon (12-16), Good evening (17-22); after that "It's late" ("Good night" means goodbye)."""
    if 5 <= hour <= 11:
        return "Good morning"
    if 12 <= hour <= 16:
        return "Good afternoon"
    if 17 <= hour <= 22:
        return "Good evening"
    return "It's late"


def greeting(already_listening: bool = False, now=None, pick=random.choice) -> str:
    """"Good evening. How can I help you today?" — or, when she was already listening, a short "Yes, I'm listening."."""
    if already_listening:
        return pick(ALREADY_LISTENING)
    hour = (time.localtime() if now is None else now).tm_hour
    return f"{part_of_day(hour)}. {pick(PROMPTS)}"
