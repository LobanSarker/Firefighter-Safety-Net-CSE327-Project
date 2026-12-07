"""Account creation and role assignment helpers.

No emails are sent by this project. Every account is created directly with a
username and password that the creator types in:

  * the platform admin creates any role from the admin dashboard,
  * a station officer adds firefighters to their own station,
  * an owner / manager adds security guards to one of their sites,
  * an owner / manager can register themselves on the public sign-up page.

The new account is active straight away, so the person can sign in with the
username and password they were given.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from .models import SiteMembership, StationMembership
from .permissions import ROLE_NAMES


def assign_role(user, role, *, station=None, site=None):
    """Give `user` exactly one dashboard role and the station/site it is scoped to.

    - Station officer / Firefighter -> one StationMembership at `station`.
    - Security guard                -> one guard SiteMembership at `site`.
    - Owner / manager               -> keeps any non-guard site memberships.
    - Other roles                   -> no station or site memberships.
    """
    # 1. Replace any previous dashboard role group with the new one.
    user.groups.remove(*user.groups.filter(name__in=ROLE_NAMES))
    group, _ = Group.objects.get_or_create(name=role)
    user.groups.add(group)

    # 2. Reset the memberships so the account only sees what the new role allows.
    user.station_memberships.all().delete()
    if role == "Owner / manager":
        # Owners may also be listed on a site as manager/viewer; only drop guard posts.
        user.site_memberships.filter(role=SiteMembership.Role.GUARD).delete()
    else:
        user.site_memberships.all().delete()

    # 3. Add the scope the new role needs.
    if role == "Station officer":
        StationMembership.objects.create(user=user, station=station, role=StationMembership.Role.OFFICER)
    elif role == "Firefighter":
        StationMembership.objects.create(user=user, station=station, role=StationMembership.Role.FIREFIGHTER)
    elif role == "Security guard":
        SiteMembership.objects.create(user=user, site=site, role=SiteMembership.Role.GUARD)


def create_account(*, username, password, role, email="", first_name="", last_name="", station=None, site=None):
    """Create an active user with the given password, then assign its role.

    The caller is expected to have validated the values with one of the account
    forms in forms.py (unique username, matching passwords, station/site chosen).
    Call this inside `transaction.atomic()` so a failed role assignment does not
    leave a half-created user behind.
    """
    user = get_user_model().objects.create_user(
        username=username,
        email=email,
        password=password,   # create_user() stores it hashed, never in plain text
        first_name=first_name,
        last_name=last_name,
    )
    assign_role(user, role, station=station, site=site)
    return user
