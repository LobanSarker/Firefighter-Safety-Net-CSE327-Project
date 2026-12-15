"""Create the demo logins that show how Firefighter Safety Net works.

The demo tells one story with several organisations:

    Firefighter Safety Net (our company, the service provider)
        admin        Platform admin   approves new sites and stations, manages users
        operator     Duty operator    Safety Control Room: checks every alert within 30 s,
                                      and decides which guard is posted at which location
    Four client companies (customers that pay for the service), each with an owner login
        owner        Karim Traders Ltd.     Karim Traders Godown, Karim General Store
        owner2       Sunrise School Trust   Sunrise School
        owner3       Rahman Garments Ltd.   Rahman Garments Factory, Rahman Garments Warehouse
        owner4       City Care Hospital     City Care Hospital, City Care Diagnostic Centre
    Security guards at the clients' locations (cancel false alarms within 60 s)
        guard        Karim Traders Godown, Karim General Store
        guard2       Sunrise School
        guard3       Rahman Garments Factory
        guard4       Rahman Garments Warehouse
        guard5       City Care Hospital, City Care Diagnostic Centre
    Lalbagh Fire Station (the fire service that responds)
        officer      Station officer  dispatch board, and chats with guards and owners
        firefighter  Firefighter      reads the hazard briefing, posts updates

Usage (after `python manage.py seed_demo_data`):

    python manage.py setup_demo_accounts                    # create / repair the accounts
    python manage.py setup_demo_accounts --reset-passwords  # also set every password to demo1234

Safe to run again: missing accounts are created, existing ones get their role, site and
station links repaired (so guard posts go back to the list below). Existing passwords,
emails and names are never changed, unless --reset-passwords is given (passwords only),
so a real account called "admin" keeps its own password.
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
STATION_NAME = "Lalbagh Fire Station"
# The station and sites come from seed_demo_data (dashboards/fixtures/demo_data.json).
STATION_KEY = "station:main"

# Staff of the provider and the fire station:
# username, role, first name, last name, organisation shown in the summary table
STAFF_ACCOUNTS = (
    ("admin", Role.PLATFORM_ADMIN, "Platform", "Admin", PROVIDER),
    ("operator", Role.DUTY_OPERATOR, "Tanvir", "Ahmed", f"{PROVIDER} · Safety Control Room"),
    ("officer", Role.STATION_OFFICER, "Shafiqul", "Islam", STATION_NAME),
    ("firefighter", Role.FIREFIGHTER, "Hasan", "Mahmud", STATION_NAME),
)

# Client companies: username, first name, last name, company, phone, the sites they own
CLIENTS = (
    ("owner", "Abdul", "Karim", "Karim Traders Ltd.", "01700-000000", ("site:2", "site:3")),
    ("owner2", "Nasrin", "Akter", "Sunrise School Trust", "01700-000002", ("site:1",)),
    ("owner3", "Mizanur", "Rahman", "Rahman Garments Ltd.", "01700-000003", ("site:4", "site:5")),
    ("owner4", "Farhana", "Chowdhury", "City Care Hospital", "01700-000004", ("site:6", "site:7")),
)

# Security guards: username, first name, last name, the sites they are posted at.
# After setup, the duty operator can move guards between sites on the "Guard posts" page.
GUARDS = (
    ("guard", "Rafiq", "Mia", ("site:2", "site:3")),
    ("guard2", "Jamal", "Uddin", ("site:1",)),
    ("guard3", "Sumon", "Hossain", ("site:4",)),
    ("guard4", "Kamal", "Sheikh", ("site:5",)),
    ("guard5", "Rina", "Begum", ("site:6", "site:7")),
)

ALL_USERNAMES = (
    [row[0] for row in STAFF_ACCOUNTS] + [row[0] for row in CLIENTS] + [row[0] for row in GUARDS]
)


class Command(BaseCommand):
    help = "Create or repair the demo accounts (password demo1234): staff, client owners and guards."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help=f"Set the password of every demo account to {DEMO_PASSWORD!r}, even accounts that already exist.",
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
        sites_by_key = {site.demo_key: site for site in Site.objects.filter(demo_key__startswith="site:")}
        needed_keys = {key for row in CLIENTS + GUARDS for key in row[-1]}
        if station is None or needed_keys - sites_by_key.keys():
            raise CommandError("The demo station and sites are missing. Run `python manage.py seed_demo_data` first.")

        reset = options["reset_passwords"]
        rows = []
        with transaction.atomic():
            for username, role, first, last, org in STAFF_ACCOUNTS:
                user, note = self._account(username, first, last, reset)
                # A superuser is already a platform admin everywhere; leave its groups alone.
                if not (role == Role.PLATFORM_ADMIN and user.is_superuser):
                    in_station = role in (Role.STATION_OFFICER, Role.FIREFIGHTER)
                    assign_role(user, role, station=station if in_station else None)
                rows.append((username, role, org, note))

            for username, first, last, company, phone, keys in CLIENTS:
                user, note = self._account(username, first, last, reset)
                self._make_owner(user, company, phone, [sites_by_key[key] for key in keys])
                rows.append((username, Role.OWNER, company, note))

            for username, first, last, keys in GUARDS:
                user, note = self._account(username, first, last, reset)
                self._post_guard(user, [sites_by_key[key] for key in keys])
                site_names = ", ".join(sites_by_key[key].name for key in keys)
                rows.append((username, Role.SECURITY_GUARD, f"Posted at {site_names}", note))

        self.stdout.write(self.style.SUCCESS("Demo accounts are ready:"))
        for username, role, org, note in rows:
            self.stdout.write(f"  {username:<12} {role:<16} {org:<56} {note}")

    def _account(self, username, first, last, reset_password):
        """Create or repair one login; return (user, what happened to the password)."""
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username, password=DEMO_PASSWORD, first_name=first, last_name=last,
            )
            return user, f"created, password {DEMO_PASSWORD}"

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
        return user, note

    def _make_owner(self, user, company, phone, sites):
        """Owner role, the company profile, and ownership of the company's sites."""
        assign_role(user, Role.OWNER)
        OwnerProfile.objects.update_or_create(
            user=user, defaults={"organization_name": company, "phone": phone},
        )
        for site in sites:
            if site.owner_id != user.pk:
                site.owner = user
                site.save(update_fields=["owner", "updated_at"])
            SiteMembership.objects.get_or_create(site=site, user=user, role=SiteMembership.Role.OWNER)
        # Drop manager links to demo sites that now belong to another client (older demo layout).
        SiteMembership.objects.filter(
            user=user, role=SiteMembership.Role.OWNER, site__demo_key__startswith="site:",
        ).exclude(site__in=sites).delete()

    def _post_guard(self, user, sites):
        """Guard role, posted at exactly these sites."""
        # assign_role() posts the guard at the first site; then add the others.
        assign_role(user, Role.SECURITY_GUARD, site=sites[0])
        for site in sites[1:]:
            SiteMembership.objects.get_or_create(site=site, user=user, role=SiteMembership.Role.GUARD)
