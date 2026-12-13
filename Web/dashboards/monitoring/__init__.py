"""Camera and heat-sensor screens, and which sites each role may watch.

    queries.py  the list of sites each role may watch
    views.py    the monitoring pages (guard, operator, station officer, firefighter)
    api.py      the live-readings JSON those pages poll every few seconds

    Role                  May watch
    Security guard        sites they are assigned to
    Duty operator         every approved site
    Station officer       every approved site
    Firefighter           approved sites whose nearest station is their own
    Owner / manager       their own sites (readings on the site page, sites/)

The device data itself comes from devices/queries.py.
"""
