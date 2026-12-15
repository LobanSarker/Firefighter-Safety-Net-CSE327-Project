"""Chat rules. Plain Python: no database access here."""
from ..core.roles import Role

# Roles that can open the chat. Guards and owners talk for their sites,
# station officers for the fire station.
CHAT_ROLES = (Role.SECURITY_GUARD, Role.OWNER, Role.STATION_OFFICER)

MAX_MESSAGE_LENGTH = 1000
# How many of the latest messages a conversation shows (older ones stay in the database).
MESSAGES_SHOWN = 100
# The mobile app receives fewer per conversation, because it reloads them every few seconds.
MESSAGES_IN_APP = 30


def message_problem(body):
    """Return what is wrong with a message text, or "" when it can be sent."""
    if not isinstance(body, str) or not body.strip():
        return "Write a message first."
    if len(body.strip()) > MAX_MESSAGE_LENGTH:
        return f"A message can be at most {MAX_MESSAGE_LENGTH} characters."
    return ""
