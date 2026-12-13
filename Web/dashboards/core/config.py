"""Settings and display text stored in the database (the DemoDataset table).

The seed_demo_data command fills this table from fixtures/demo_data.json. Values such
as hardware prices or the critical-zone score can then be changed without editing code.

Use the named functions below; they all read through setting().
"""
from copy import deepcopy

from django.core.exceptions import ImproperlyConfigured
from django.db.utils import DatabaseError

from ..models import DemoDataset


# Marker meaning "no default given" (None could be a real stored value).
_REQUIRED = object()

# Used when the database has not been seeded yet, so saving a new site still works.
DEFAULT_CRITICAL_TOTAL = 9


def setting(key, default=_REQUIRED):
    """Return a fresh copy of one stored value.

    When the value is missing, return `default` if one was given; otherwise raise an
    error that explains how to fix it.
    """
    try:
        return deepcopy(DemoDataset.objects.values_list("payload", flat=True).get(key=key))
    except DemoDataset.DoesNotExist as exc:
        if default is not _REQUIRED:
            return default
        raise ImproperlyConfigured(f"Demo dataset '{key}' is missing; run seed_demo_data.") from exc
    except DatabaseError as exc:
        raise ImproperlyConfigured("The application database is unavailable.") from exc


def critical_total():
    """Zone risk score (ignition + fuel + people + value) from which a camera is added."""
    return setting("critical_total", default=DEFAULT_CRITICAL_TOTAL)


def prices():
    """Hardware price book in taka, keyed by item (camera_node, heat_sensor, ...)."""
    return setting("prices")


def sensors_per_board():
    """How many heat sensors share one ESP32 board."""
    return setting("sensors_per_board")


def zone_templates():
    """Ready-made zone lists per site type, offered by the site planner."""
    return setting("zone_templates")
