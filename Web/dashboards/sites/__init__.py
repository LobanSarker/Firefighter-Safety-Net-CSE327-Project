"""Owner / manager sites: the premises, their risk zones and hazardous materials.

    rules.py    critical-zone rule, hardware cost estimate, site status from alerts
    queries.py  site cards for the owner pages
    actions.py  submit a new site, add a hazard, mark hazards reviewed, refresh status
    views.py    owner pages: my sites, site detail, site planner, device forms
    api.py      JSON endpoints used by the site planner and hazard editor
    forms.py    the site-submission and hazard forms

Uses devices/ for the cameras and sensors of each zone.
"""
