"""Content of the public home page. Never changes data."""
from ..core import config
from ..sites.rules import hardware_estimate, recommend

# The home page's worked example uses the planner's ready-made "School" zone list.
EXAMPLE_SITE_TYPE = "School"


def school_hardware_cost():
    """Hardware cost of a typical school, computed with the same rules as the site planner.

    Uses the zone template rather than a site row, so the home page still works on a
    fresh database and does not change when someone edits a demo site.
    """
    threshold = config.critical_total()
    zones = [recommend(dict(zone), threshold) for zone in config.zone_templates().get(EXAMPLE_SITE_TYPE, [])]
    return hardware_estimate(zones, config.prices(), config.sensors_per_board())["total"]


def landing():
    """Everything the home page shows (texts and figures come from the DemoDataset table)."""
    return {
        "stats": config.setting("problem_stats"),
        "steps": config.setting("steps"),
        "hierarchy": config.setting("hierarchy"),
        "plans": config.setting("plans"),
        "team": config.setting("project_team"),
        "school_estimate": school_hardware_cost(),
    }
