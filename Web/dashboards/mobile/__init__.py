"""The JSON API the Flutter mobile app uses. Same accounts and data as the website.

    rules.py       which website roles may use the app, and readable labels (no database)
    actions.py     create, check and remove the app's sign-in tokens
    throttle.py    slows down password guessing on the app's sign-in endpoint
    middleware.py  signs in requests that carry a token (Authorization: Bearer ...)
    queries.py     builds the one JSON "state" reply each app screen reads
    api.py         the endpoints: sign in, sign out, state, and the deadline ping

The app's buttons call the same JSON endpoints as the website's scripts
(/api/alerts/<id>/actions/, /api/incidents/<id>/teams/, ...), so both clients run the
same rules and write the same audit log. A change made in the app shows on the website
at the next refresh, and the other way round.
"""
