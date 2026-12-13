"""Shared building blocks used by every feature folder.

    roles.py    the six role names, written once
    access.py   every "is this user allowed?" check, plus the page/API decorators
    audit.py    the only code that writes the audit log (AuditEvent rows)
    geo.py      distance between two points and the nearest fire station
    display.py  how a person's name is shown
    http.py     small helpers for reading requests and building JSON errors
    config.py   settings stored in the DemoDataset table (prices, thresholds, ...)

Nothing in core/ imports a feature folder, so features can depend on core freely.
"""
