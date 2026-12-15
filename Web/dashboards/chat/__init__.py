"""Chat between a site and its fire station.

Who talks to whom: the security guards and owners of a site on one side, the station
officers of the site's nearest fire station on the other. One conversation per site.

    rules.py     who may chat, message length (no database)
    queries.py   conversation lists and messages for one user (read only)
    actions.py   post_message(): the only place a chat message is saved
    views.py     /messages/  the chat page of the website
    api.py       JSON for the page's live refresh and for the mobile app

The mobile app gets its conversations inside /api/v1/state/ (mobile/queries.py) and
sends messages with the same api.py endpoint as the website.
"""
