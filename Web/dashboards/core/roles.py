"""The six dashboard roles.

Each role is a Django auth Group with exactly this name, so these strings must not
change once accounts exist. Always use the constants (Role.DUTY_OPERATOR) instead of
typing the text, so a typo fails loudly instead of silently denying access.

Used by: core/access.py (permission checks), accounts/ (creating accounts and changing
roles), every views.py (which role may open a page), and the seed_demo_data command.
"""


class Role:
    OWNER = "Owner / manager"
    DUTY_OPERATOR = "Duty operator"
    SECURITY_GUARD = "Security guard"
    STATION_OFFICER = "Station officer"
    FIREFIGHTER = "Firefighter"
    PLATFORM_ADMIN = "Platform admin"


# Every role, in the order the admin panel lists them.
ROLE_NAMES = (
    Role.OWNER,
    Role.DUTY_OPERATOR,
    Role.SECURITY_GUARD,
    Role.STATION_OFFICER,
    Role.FIREFIGHTER,
    Role.PLATFORM_ADMIN,
)

# Roles that belong to a fire station (they need a station when the account is made).
STATION_ROLES = (Role.STATION_OFFICER, Role.FIREFIGHTER)
