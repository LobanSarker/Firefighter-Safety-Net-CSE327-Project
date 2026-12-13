"""Create accounts and change roles. Each public function is one transaction and is audited.

    sign_up_owner             public sign-up page (the owner chooses their own password)
    create_account_as_admin   admin panel: any role
    add_firefighter           dispatch board: station officer adds a firefighter
    add_site_guard            site page: owner adds a guard for that site
    change_role               admin panel: give an existing account another role

assign_role() is the single place that decides which station/site links a role keeps.
The forms in accounts/forms.py must have validated the values first.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction

from ..core import audit
from ..core.access import role_of
from ..core.roles import ROLE_NAMES, Role
from ..models import OwnerProfile, SiteMembership, StationMembership


class RoleChangeConflict(Exception):
    """A role change that is never allowed (answered with HTTP 409 by accounts/api.py)."""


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
    if role == Role.OWNER:
        # Owners may also be listed on a site as manager; only drop guard posts.
        user.site_memberships.filter(role=SiteMembership.Role.GUARD).delete()
    else:
        user.site_memberships.all().delete()

    # 3. Add the scope the new role needs.
    if role == Role.STATION_OFFICER:
        StationMembership.objects.create(user=user, station=station, role=StationMembership.Role.OFFICER)
    elif role == Role.FIREFIGHTER:
        StationMembership.objects.create(user=user, station=station, role=StationMembership.Role.FIREFIGHTER)
    elif role == Role.SECURITY_GUARD:
        SiteMembership.objects.create(user=user, site=site, role=SiteMembership.Role.GUARD)


def _new_user(values, role, *, station=None, site=None):
    """Create an active user from cleaned form values and give it its role."""
    user = get_user_model().objects.create_user(
        username=values["username"],
        email=values.get("email", ""),
        password=values["password1"],  # create_user() stores it hashed, never in plain text
        first_name=values.get("first_name", ""),
        last_name=values.get("last_name", ""),
    )
    assign_role(user, role, station=station, site=site)
    return user


@transaction.atomic
def sign_up_owner(values):
    """Create an owner account from the public sign-up form, with its business profile."""
    user = _new_user(values, Role.OWNER)
    OwnerProfile.objects.create(
        user=user,
        organization_name=values["organization_name"],
        phone=values["phone"],
        verification_document=values.get("verification_document") or "",
    )
    audit.record("owner_signed_up", actor=user, details={"username": user.username})
    return user


@transaction.atomic
def create_account_as_admin(actor, values):
    """Platform admin creates an account of any role (values come from CreateUserForm)."""
    role, station, site = values["role"], values.get("station"), values.get("site")
    user = _new_user(values, role, station=station, site=site)
    audit.record("account_created", actor=actor, details={
        "target_user_id": user.pk,
        "target_username": user.username,
        "role": role,
        "station_id": station.pk if station else None,
        "site_id": site.pk if site else None,
    })
    return user


@transaction.atomic
def add_firefighter(actor, station, values):
    """Station officer adds a firefighter to their own station."""
    user = _new_user(values, Role.FIREFIGHTER, station=station)
    audit.record("firefighter_added", actor=actor, details={
        "target_user_id": user.pk, "target_username": user.username, "station_id": station.pk,
    })
    return user


@transaction.atomic
def add_site_guard(actor, site, values):
    """Owner adds a security guard to one of their sites."""
    user = _new_user(values, Role.SECURITY_GUARD, site=site)
    audit.record("guard_added", actor=actor, site=site, details={
        "target_user_id": user.pk, "target_username": user.username,
    })
    return user


@transaction.atomic
def change_role(actor, user, role, *, station=None, site=None):
    """Give `user` a new role (or a new station/site for the same role).

    Safety rules:
      * only a superuser can make someone a platform admin        -> PermissionDenied
      * a superuser's own role cannot be changed here              -> RoleChangeConflict
      * an admin cannot remove their own platform-admin role        -> RoleChangeConflict
    Returns True when the role itself changed, False when only the station/site changed.
    """
    if role == Role.PLATFORM_ADMIN and not actor.is_superuser:
        raise PermissionDenied("Only a superuser can grant platform-admin access.")
    if user.is_superuser and role != Role.PLATFORM_ADMIN:
        raise RoleChangeConflict("A superuser role cannot be changed here.")
    if user.pk == actor.pk and role != Role.PLATFORM_ADMIN:
        raise RoleChangeConflict("You cannot remove your own platform-admin role.")

    previous = role_of(user)
    assign_role(user, role, station=station, site=site)
    role_changed = previous != role
    audit.record(
        "user_role_changed" if role_changed else "user_role_assignment_updated",
        actor=actor,
        details={
            "target_user_id": user.pk,
            "target_username": user.get_username(),
            "previous_role": previous,
            "role": role,
            "station_id": station.pk if station else None,
            "site_id": site.pk if site else None,
        },
    )
    return role_changed
