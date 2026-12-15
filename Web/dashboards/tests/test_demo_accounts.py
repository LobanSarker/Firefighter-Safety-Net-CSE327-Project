"""The setup_demo_accounts command: working logins for every role, clients and guards, with the right links."""
from io import StringIO

from django.contrib.auth import authenticate, get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from ..accounts.views import home_page_for
from ..management.commands.setup_demo_accounts import ALL_USERNAMES
from ..core.access import role_of
from ..core.roles import Role
from ..models import OwnerProfile, Site, SiteMembership, StationMembership

EXPECTED_ROLES = {
    "admin": Role.PLATFORM_ADMIN,
    "operator": Role.DUTY_OPERATOR,
    "owner": Role.OWNER,
    "guard": Role.SECURITY_GUARD,
    "officer": Role.STATION_OFFICER,
    "firefighter": Role.FIREFIGHTER,
}


def run(*args):
    call_command("setup_demo_accounts", *args, stdout=StringIO())


@override_settings(DEBUG=True)
class DemoAccountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())

    def test_every_demo_login_works_and_opens_its_own_dashboard(self):
        run()
        User = get_user_model()
        for username, role in EXPECTED_ROLES.items():
            with self.subTest(username=username):
                self.assertIsNotNone(authenticate(username=username, password="demo1234"))
                user = User.objects.get(username=username)
                self.assertEqual(role_of(user), role)
                self.client.force_login(user)
                response = self.client.get(reverse(home_page_for(user)))
                self.assertEqual(response.status_code, 200)

    def test_each_client_owns_its_sites_and_each_site_has_a_guard(self):
        run()
        User = get_user_model()
        sites = Site.objects.filter(demo_key__startswith="site:")
        self.assertEqual(sites.count(), 7)
        companies = {
            "owner": ("Karim Traders Ltd.", {"site:2", "site:3"}),
            "owner2": ("Sunrise School Trust", {"site:1"}),
            "owner3": ("Rahman Garments Ltd.", {"site:4", "site:5"}),
            "owner4": ("City Care Hospital", {"site:6", "site:7"}),
        }
        for username, (company, keys) in companies.items():
            with self.subTest(owner=username):
                owner = User.objects.get(username=username)
                self.assertEqual(role_of(owner), Role.OWNER)
                self.assertEqual(OwnerProfile.objects.get(user=owner).organization_name, company)
                self.assertEqual(set(sites.filter(owner=owner).values_list("demo_key", flat=True)), keys)
        for site in sites:
            with self.subTest(site=site.name):
                self.assertTrue(SiteMembership.objects.filter(site=site, role=SiteMembership.Role.GUARD).exists())
        guard = User.objects.get(username="guard")
        self.assertEqual(
            set(SiteMembership.objects.filter(user=guard).values_list("site__demo_key", flat=True)),
            {"site:2", "site:3"},
        )
        stations = StationMembership.objects.filter(user__username__in=("officer", "firefighter"))
        self.assertEqual({m.station.demo_key for m in stations}, {"station:main"})

    def test_running_twice_changes_nothing_and_keeps_real_passwords(self):
        User = get_user_model()
        User.objects.create_superuser("admin", "me@example.com", "my-own-password", first_name="Real")
        run()
        run()
        admin = User.objects.get(username="admin")
        self.assertTrue(admin.check_password("my-own-password"))  # not replaced by demo1234
        self.assertEqual((admin.first_name, admin.email), ("Real", "me@example.com"))
        self.assertEqual(User.objects.filter(username__in=ALL_USERNAMES).count(), len(ALL_USERNAMES))
        self.assertEqual(SiteMembership.objects.filter(user__username="guard").count(), 2)

        run("--reset-passwords")
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("demo1234"))

    @override_settings(DEBUG=False)
    def test_refuses_on_a_production_database_without_force(self):
        with self.assertRaises(CommandError):
            run()

    @override_settings(DEBUG=False)
    def test_hosted_demo_build_works_with_force(self):
        """What Web/render_build.sh runs on Render, where DEBUG is False."""
        run("--force")
        self.assertIsNotNone(authenticate(username="guard5", password="demo1234"))

    def test_explains_what_to_do_when_demo_data_is_missing(self):
        Site.objects.all().delete()
        with self.assertRaisesMessage(CommandError, "seed_demo_data"):
            run()
