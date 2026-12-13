"""Fire alerts: from detection, through the control room and guard, to escalation.

    rules.py      THE table of alert actions: who may do each one, from which status, to which status
    actions.py    apply an action to an alert (confirm, cancel, escalate, ...)
    deadlines.py  automatic escalation when the operator or guard deadline runs out
    queries.py    alert lists for the control room, guard and owner pages
    views.py      control room and guard pages
    api.py        the JSON endpoint the buttons call

An escalated alert opens an incident through incidents/actions.py.
"""
