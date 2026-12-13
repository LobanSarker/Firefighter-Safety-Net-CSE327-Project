"""How things are shown on screen: people's names and bar-chart widths."""


def display_name(user, default=""):
    """A user's full name, or their username when no name was entered.

    Returns `default` when there is no user (for example a deleted account or an
    automatic system action).
    """
    if user is None:
        return default
    return user.get_full_name() or user.get_username()


def add_bar_widths(rows):
    """Give each {"value": n} row a "pct" (0-100) relative to the largest value,
    which the bar charts use as the bar width. Returns the same list."""
    top = max((row["value"] for row in rows), default=0) or 1
    for row in rows:
        row["pct"] = round(row["value"] * 100 / top)
    return rows
