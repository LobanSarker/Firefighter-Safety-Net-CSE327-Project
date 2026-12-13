"""The setup_demo_accounts command: one working login per role, with the right links."""
from io import StringIO

from django.contrib.auth import authenticate, get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from ..accounts.views import home_page_for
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

    def test_customer_company_owns_the_sites_and_guard_watches_them(self):
        run()
        owner = get_user_model().objects.get(username="owner")
        guard = get_user_model().objects.get(username="guard")
        sites = Site.objects.filter(demo_key__startswith="site:")
        self.assertEqual(OwnerProfile.objects.get(user=owner).organization_name, "Karim Traders Ltd.")
        self.assertTrue(all(site.owner_id == owner.pk for site in sites))
        self.assertEqual(
            SiteMembership.objects.filter(user=guard, role=SiteMembership.Role.GUARD).count(), sites.count(),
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
        self.assertEqual(User.objects.filter(username__in=EXPECTED_ROLES).count(), 6)
        self.assertEqual(SiteMembership.objects.filter(user__username="guard").count(), 3)

        run("--reset-passwords")
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("demo1234"))

    @override_settings(DEBUG=False)
    def test_refuses_on_a_production_database_without_force(self):
        with self.assertRaises(CommandError):
            run()

    def test_explains_what_to_do_when_demo_data_is_missing(self):
        Site.objects.all().delete()
        with self.assertRaisesMessage(CommandError, "seed_demo_data"):
            run()
