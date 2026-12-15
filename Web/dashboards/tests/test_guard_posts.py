"""The duty operator's "Guard posts" page: posting guards at locations and removing them."""
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import AuditEvent, Site, SiteMembership


@override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False)
class GuardPostTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        User = get_user_model()
        cls.operator = User.objects.get(username="operator")
        cls.guard = User.objects.get(username="guard")
        cls.guard3 = User.objects.get(username="guard3")
        cls.hospital = Site.objects.get(demo_key="site:6")

    def setUp(self):
        self.client.force_login(self.operator)

    def is_posted(self, guard, site):
        return SiteMembership.objects.filter(user=guard, site=site, role=SiteMembership.Role.GUARD).exists()

    def test_page_lists_every_location_with_its_client_and_guards(self):
        response = self.client.get(reverse("dashboards:guard_posts"))
        self.assertEqual(response.status_code, 200)
        for site in Site.objects.filter(demo_key__startswith="site:"):
            self.assertContains(response, site.name)
        self.assertContains(response, "City Care Hospital")   # a client company
        self.assertContains(response, "@guard5")

    def test_operator_posts_a_guard_at_a_second_location(self):
        response = self.client.post(reverse("dashboards:post_guard", args=[self.hospital.pk]), {"guard": self.guard3.pk})
        self.assertRedirects(response, f"{reverse('dashboards:guard_posts')}#site-{self.hospital.pk}")
        self.assertTrue(self.is_posted(self.guard3, self.hospital))
        self.assertTrue(self.is_posted(self.guard3, Site.objects.get(demo_key="site:4")))  # first post kept
        self.assertTrue(AuditEvent.objects.filter(action="guard_posted", site=self.hospital, actor=self.operator).exists())

        # The guard now sees the hospital on their own pages.
        self.client.force_login(self.guard3)
        self.assertContains(self.client.get(reverse("dashboards:guard_monitoring")), self.hospital.name)

    def test_operator_removes_a_guard_from_a_location(self):
        store = Site.objects.get(demo_key="site:3")
        response = self.client.post(reverse("dashboards:remove_guard_post", args=[store.pk, self.guard.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.is_posted(self.guard, store))
        self.assertTrue(self.guard.is_active)  # the account itself is kept
        self.assertTrue(AuditEvent.objects.filter(action="guard_post_removed", site=store).exists())

    def test_posting_twice_or_posting_a_non_guard_is_refused(self):
        store = Site.objects.get(demo_key="site:3")
        self.client.post(reverse("dashboards:post_guard", args=[store.pk]), {"guard": self.guard.pk})
        self.assertEqual(SiteMembership.objects.filter(user=self.guard, site=store).count(), 1)

        owner = get_user_model().objects.get(username="owner")
        self.client.post(reverse("dashboards:post_guard", args=[self.hospital.pk]), {"guard": owner.pk})
        self.assertFalse(self.is_posted(owner, self.hospital))

    def test_only_the_duty_operator_can_change_guard_posts(self):
        for username in ("guard", "owner", "officer"):
            with self.subTest(username=username):
                self.client.force_login(get_user_model().objects.get(username=username))
                self.assertEqual(self.client.get(reverse("dashboards:guard_posts")).status_code, 403)
                response = self.client.post(
                    reverse("dashboards:post_guard", args=[self.hospital.pk]), {"guard": self.guard3.pk},
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(self.is_posted(self.guard3, self.hospital))
