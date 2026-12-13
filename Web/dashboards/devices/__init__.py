"""Cameras, heat sensors and guard boxes installed at a site.

    rules.py     is a device online, stale or offline?
    queries.py   device lists and the live readings sent to monitoring screens
    actions.py   adding devices to new zones, maintenance records, camera stream setup
    readings.py  THE entry point for data from real hardware (ESP32 + DS18B20)
    forms.py     the camera-stream and maintenance forms on the owner's site page

There are no pages of its own: the owner's site page (sites/) and the monitoring
screens (monitoring/) show this data.
"""
