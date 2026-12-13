"""Create the six demo logins that show how Firefighter Safety Net works, one per role.

The demo tells one story with three organisations:

    Firefighter Safety Net (our company, the service provider)
        admin        Platform admin   approves new sites and stations, manages users
        operator     Duty operator    Safety Control Room: checks every alert within 30 s
    Karim Traders Ltd. (a customer company that pays for the service)
        owner        Owner / manager  registers sites, zones, sensors and hazard profiles
        guard        Security guard   at the customer's sites: cancels false alarms within 60 s
    Lalbagh Fire Station (the fire service that responds)
        officer      Station officer  dispatch board: assigns teams, closes incidents
        firefighter  Firefighter      reads the hazard briefing, posts updates

Usage (after `python manage.py seed_demo_data`):

    python manage.py setup_demo_accounts                    # create / repair the accounts
    python manage.py setup_demo_accounts --reset-passwords  # also set every password to demo1234

Safe to run again: missing accounts are created, existing ones get their role, site and
station links repaired. Existing passwords, emails and names are never changed, unless
--reset-passwords is given (passwords only), so a real account called "admin" keeps
its own password.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from dashboards.accounts.actions import assign_role
from dashboards.core.roles import Role
from dashboards.models import FireStation, OwnerProfile, Site, SiteMembership

DEMO_PASSWORD = "demo1234"

PROVIDER = "Firefighter Safety Net"
CUSTOMER = "Karim Traders Ltd."
CUSTOMER_PHONE = "01700-000000"
# The station and sites come from seed_demo_data (dashboards/fixtures/demo_data.json).
STATION_KEY = "station:main"
CUSTOMER_SITE_KEYS = ("site:1", "site:2", "site:3")

# username, role, first name, last name, organisation shown in the summary table
DEMO_ACCOUNTS = (
    ("admin", Role.PLATFORM_ADMIN, "Platform", "Admin", PROVIDER),
    ("operator", Role.DUTY_OPERATOR, "Tanvir", "Ahmed", f"{PROVIDER} · Safety Control Room"),
    ("owner", Role.OWNER, "Abdul", "Karim", f"{CUSTOMER} (customer)"),
    ("guard", Role.SECURITY_GUARD, "Rafiq", "Mia", f"{CUSTOMER} (customer)"),
    ("officer", Role.STATION_OFFICER, "Shafiqul", "Islam", "Lalbagh Fire Station"),
    ("firefighter", Role.FIREFIGHTER, "Hasan", "Mahmud", "Lalbagh Fire Station"),
)


class Command(BaseCommand):
    help = "Create or repair the six demo accounts (password demo1234), one for each role."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help=f"Set the password of all six accounts to {DEMO_PASSWORD!r}, even accounts that already exist.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow demo accounts in a database running with DEBUG=False (e.g. a hosted demo).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to create demo accounts with DEBUG=False, because anyone who knows "
                f"the password {DEMO_PASSWORD!r} could sign in. Pass --force for a demo server."
            )
        station = FireStation.objects.filter(demo_key=STATION_KEY).first()
        sites = list(Site.objects.filter(demo_key__in=CUSTOMER_SITE_KEYS).order_by("pk"))
        if station is None or not sites:
            raise CommandError("The demo station and sites are missing. Run `python manage.py seed_demo_data` first.")

        with transaction.atomic():
            rows = [
                self._set_up(username, role, first, last, station, sites, options["reset_passwords"]) + (org,)
                for username, role, first, last, org in DEMO_ACCOUNTS
            ]

        self.stdout.write(self.style.SUCCESS("Demo accounts are ready:"))
        for username, role, note, org in rows:
            self.stdout.write(f"  {username:<12} {role:<16} {org:<46} {note}")
        self.stdout.write(f"Sites of {CUSTOMER}: " + ", ".join(site.name for site in sites))

    def _set_up(self, username, role, first, last, station, sites, reset_password):
        """Create or repair one account; return (username, role, what happened to the password)."""
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username, password=DEMO_PASSWORD, first_name=first, last_name=last,
            )
            note = f"created, password {DEMO_PASSWORD}"
        else:
            # Fill in a name only where none was entered; never overwrite someone's real details.
            if not user.first_name and not user.last_name:
                user.first_name, user.last_name = first, last
            if not user.is_active:
                user.is_active = True
            if reset_password:
                user.set_password(DEMO_PASSWORD)
                note = f"password reset to {DEMO_PASSWORD}"
            else:
                note = "existing password kept"
            user.save()

        # A superuser is already a platform admin everywhere; leave its groups alone.
        if not (role == Role.PLATFORM_ADMIN and user.is_superuser):
            assign_role(
                user, role,
                station=station if role in (Role.STATION_OFFICER, Role.FIREFIGHTER) else None,
                site=sites[0] if role == Role.SECURITY_GUARD else None,
            )

        if role == Role.OWNER:
            OwnerProfile.objects.update_or_create(
                user=user, defaults={"organization_name": CUSTOMER, "phone": CUSTOMER_PHONE},
            )
            for site in sites:
                if site.owner_id != user.pk:
                    site.owner = user
                    site.save(update_fields=["owner", "updated_at"])
                SiteMembership.objects.get_or_create(site=site, user=user, role=SiteMembership.Role.OWNER)
        if role == Role.SECURITY_GUARD:
            # assign_role() posted the guard at the first site; the customer's other sites too.
            for site in sites[1:]:
                SiteMembership.objects.get_or_create(site=site, user=user, role=SiteMembership.Role.GUARD)
        return (username, role, note)
