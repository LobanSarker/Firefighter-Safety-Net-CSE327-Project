"""Fire-station side: incidents opened from escalated alerts.

    actions.py  open an incident, assign teams, post/acknowledge updates, close it
    queries.py  dispatch board, update feed, incident log and station analytics
    views.py    dispatch board and incident log pages, plus their form posts
    api.py      JSON endpoints for team assignment and the live update feed
    forms.py    the incident-update and closeout forms

Incidents are opened by alerts/ (an operator escalates, or a deadline runs out).
"""
