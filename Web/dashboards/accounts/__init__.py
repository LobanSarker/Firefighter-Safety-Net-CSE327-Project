"""User accounts: signing in, signing up, creating accounts and changing roles.

No emails are ever sent. Every account is created with a username and password that
the creator types in and passes on:

    who creates it            what                         page
    platform admin            any role                     admin panel
    station officer           firefighters at own station  dispatch board
    owner / manager           guards for one of own sites  site page
    the owner themself        an owner account             public sign-up page

    actions.py  create accounts, give a role, change a role (with the safety rules)
    views.py    login, logout, sign-up and the three "create account" form posts
    api.py      the admin panel's "change role" JSON endpoint
    forms.py    the account forms (password rules, unique username/email)
"""
