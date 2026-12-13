"""Creating accounts, signing up and adding guards/firefighters (no email is ever sent)."""
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    AuditEvent,
    Device,
    FireStation,
    OwnerProfile,
    SiteMembership,
    Site,
    StationMembership,
    Zone,
)


class AccountCreationAndSignupTests(TestCase):
    """Accounts are created directly with a password; no email is ever sent."""

    PASSWORD = "A-Very-Strong-Password-471!"

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            "accounts-admin", email="admin@example.test", password="admin-pass",
        )
        self.owner = User.objects.create_user("owner", email="owner@example.test", password="owner-pass")
        owner_group, _ = Group.objects.get_or_create(name="Owner / manager")
        self.owner.groups.add(owner_group)
        self.station = FireStation.objects.create(
            name="Dhaka Central", code="D-01", lat=23.72, lng=90.41,
        )
        self.site = Site.objects.create(
            owner=self.owner, name="Guarded Warehouse", site_type="Warehouse", address="Dhaka",
            lat=23.72, lng=90.41,
        )

    def _account_data(self, username, **extra):
        """POST data shared by every account-creation form."""
        data = {
            "username": username,
            "password1": self.PASSWORD,
            "password2": self.PASSWORD,
            "email": "",
            "first_name": "",
            "last_name": "",
        }
        data.update(extra)
        return data

    def test_admin_creates_active_station_officer_with_assigned_password(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("dashboards:create_user"), self._account_data(
            "nadia.rahman",
            email="new-officer@example.test",
            first_name="Nadia",
            last_name="Rahman",
            role="Station officer",
            station=str(self.station.pk),
            site="",
        ))
        self.assertRedirects(response, reverse("dashboards:admin_panel"), fetch_redirect_response=False)

        user = get_user_model().objects.get(username="nadia.rahman")
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertEqual(user.email, "new-officer@example.test")
        self.assertTrue(user.groups.filter(name="Station officer").exists())
        self.assertEqual(user.station_memberships.get().station, self.station)
        self.assertEqual(user.station_memberships.get().role, StationMembership.Role.OFFICER)
        self.assertTrue(AuditEvent.objects.filter(
            actor=self.admin, action="account_created", details__target_user_id=user.pk,
        ).exists())
        self.assertEqual(len(mail.outbox), 0)

        # The new user can sign in straight away with the password the admin chose.
        self.client.logout()
        response = self.client.post(reverse("dashboards:login"), {
            "username": "nadia.rahman", "password": self.PASSWORD,
        })
        self.assertRedirects(response, reverse("dashboards:dispatch"), fetch_redirect_response=False)

    def test_admin_can_create_every_role(self):
        self.client.force_login(self.admin)
        for index, role in enumerate(("Duty operator", "Station officer", "Firefighter",
                                      "Security guard", "Owner / manager", "Platform admin")):
            response = self.client.post(reverse("dashboards:create_user"), self._account_data(
                f"user-{index}", role=role, station=str(self.station.pk), site=str(self.site.pk),
            ))
            self.assertRedirects(response, reverse("dashboards:admin_panel"), fetch_redirect_response=False)
            user = get_user_model().objects.get(username=f"user-{index}")
            self.assertEqual(list(user.groups.values_list("name", flat=True)), [role])
            # A station/site is only kept for the roles that use it.
            self.assertEqual(user.station_memberships.exists(), role in ("Station officer", "Firefighter"))
            self.assertEqual(user.site_memberships.exists(), role == "Security guard")

    def test_admin_create_rejects_bad_passwords_missing_scope_and_duplicates(self):
        self.client.force_login(self.admin)
        url = reverse("dashboards:create_user")
        User = get_user_model()

        # Passwords that do not match.
        self.client.post(url, self._account_data("mismatch", role="Duty operator", password2="Something-Else-123!"))
        # A password that fails Django's validators (too short, all digits).
        self.client.post(url, self._account_data("weak", role="Duty operator", password1="1234", password2="1234"))
        # A guard with no site.
        self.client.post(url, self._account_data("no-site-guard", role="Security guard", site=""))
        # A username that is already taken (case-insensitive).
        self.client.post(url, self._account_data("OWNER", role="Duty operator"))
        # An email that is already taken.
        self.client.post(url, self._account_data("dupe-email", role="Duty operator", email="owner@example.test"))

        for username in ("mismatch", "weak", "no-site-guard", "dupe-email"):
            self.assertFalse(User.objects.filter(username=username).exists(), username)
        self.assertEqual(User.objects.filter(username__iexact="owner").count(), 1)

    def test_only_a_superuser_can_create_a_platform_admin(self):
        staff_admin = get_user_model().objects.create_user("staff-admin", password="staff-pass")
        group, _ = Group.objects.get_or_create(name="Platform admin")
        staff_admin.groups.add(group)
        self.client.force_login(staff_admin)
        self.client.post(reverse("dashboards:create_user"), self._account_data("new-admin", role="Platform admin"))
        self.assertFalse(get_user_model().objects.filter(username="new-admin").exists())

    def test_owner_signup_creates_active_account_and_private_document(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            upload = SimpleUploadedFile(
                "business-license.pdf", b"%PDF-1.4\nexample document", content_type="application/pdf",
            )
            response = self.client.post(reverse("dashboards:owner_signup"), self._account_data(
                "sara.khan",
                first_name="Sara",
                last_name="Khan",
                email="sara@example.test",
                organization_name="Khan Textiles",
                phone="+8801700000000",
                verification_document=upload,
            ))
            self.assertRedirects(response, reverse("dashboards:owner_sites"), fetch_redirect_response=False)
            user = get_user_model().objects.get(username="sara.khan")
            profile = OwnerProfile.objects.get(user=user)
            self.assertTrue(user.is_active)
            self.assertTrue(user.check_password(self.PASSWORD))
            self.assertTrue(user.groups.filter(name="Owner / manager").exists())
            self.assertEqual(profile.organization_name, "Khan Textiles")
            self.assertEqual(profile.phone, "+8801700000000")
            self.assertTrue(Path(profile.verification_document.path).is_file())
            self.assertEqual(len(mail.outbox), 0)

            # The owner is signed in, but only an admin may download the document.
            self.assertEqual(self.client.get(reverse("dashboards:owner_document_download", args=[user.pk])).status_code, 403)
            self.client.force_login(self.admin)
            download = self.client.get(reverse("dashboards:owner_document_download", args=[user.pk]))
            self.assertEqual(download.status_code, 200)
            self.assertTrue(download["Content-Disposition"].startswith("attachment;"))
            self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4\nexample document")

    def test_public_signup_is_owner_only_and_login_links_to_signup(self):
        response = self.client.get(reverse("dashboards:owner_signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create an owner account")
        self.assertContains(self.client.get(reverse("dashboards:login")), reverse("dashboards:owner_signup"))

        # Extra fields such as "role" are ignored: public sign-up always makes an owner.
        response = self.client.post(reverse("dashboards:owner_signup"), self._account_data(
            "public-owner", first_name="Public", email="public-owner@example.test",
            organization_name="Public Business", phone="", role="Platform admin",
        ))
        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(username="public-owner")
        self.assertEqual(list(user.groups.values_list("name", flat=True)), ["Owner / manager"])
        self.assertFalse(user.is_superuser)

    def test_station_officer_can_add_firefighter_only_to_their_station(self):
        officer = get_user_model().objects.create_user(
            "station-officer", email="officer@example.test", password="officer-pass",
        )
        officer_group, _ = Group.objects.get_or_create(name="Station officer")
        officer.groups.add(officer_group)
        StationMembership.objects.create(
            user=officer, station=self.station, role=StationMembership.Role.OFFICER,
        )
        other_station = FireStation.objects.create(name="South Station", code="S-02", lat=23.6, lng=90.3)
        self.client.force_login(officer)

        response = self.client.post(reverse("dashboards:add_firefighter"), self._account_data(
            "mina.akter",
            first_name="Mina",
            last_name="Akter",
            station_id=str(other_station.pk),  # The endpoint ignores client-selected station IDs.
        ))
        self.assertRedirects(response, reverse("dashboards:dispatch"), fetch_redirect_response=False)
        user = get_user_model().objects.get(username="mina.akter")
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertTrue(user.groups.filter(name="Firefighter").exists())
        self.assertEqual(user.station_memberships.get().station, self.station)
        self.assertEqual(user.station_memberships.get().role, StationMembership.Role.FIREFIGHTER)
        self.assertEqual(len(mail.outbox), 0)

    def test_owner_can_add_guard_to_owned_site_only(self):
        data = self._account_data("kamal.guard", first_name="Kamal", last_name="Hossain")
        url = reverse("dashboards:add_site_guard", args=[self.site.pk])

        # The public client is anonymous, so it cannot create a guard account.
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertFalse(get_user_model().objects.filter(username="kamal.guard").exists())

        # Another owner cannot add guards to a site they do not manage.
        other_owner = get_user_model().objects.create_user("other-owner", password="other-pass")
        other_owner.groups.add(Group.objects.get(name="Owner / manager"))
        self.client.force_login(other_owner)
        self.assertEqual(self.client.post(url, data).status_code, 404)

        self.client.force_login(self.owner)
        response = self.client.post(url, data)
        self.assertRedirects(
            response,
            reverse("dashboards:owner_site_detail", args=[self.site.pk]),
            fetch_redirect_response=False,
        )
        user = get_user_model().objects.get(username="kamal.guard")
        self.assertTrue(user.check_password(self.PASSWORD))
        self.assertTrue(user.groups.filter(name="Security guard").exists())
        self.assertEqual(user.site_memberships.get().site, self.site)
        self.assertEqual(user.site_memberships.get().role, SiteMembership.Role.GUARD)

        self.client.logout()
        response = self.client.post(reverse("dashboards:login"), {
            "username": "kamal.guard", "password": self.PASSWORD,
        })
        self.assertRedirects(response, reverse("dashboards:guard_dashboard"), fetch_redirect_response=False)

    def test_owner_can_configure_camera_stream_and_view_database_sensor_readings(self):
        call_command("seed_demo_data", verbosity=0, force=True)
        zone = Zone.objects.create(
            site=self.site, name="Boiler room", ignition=3, fuel=2, people=1, value=2,
            temperature=48.5,
        )
        camera = Device.objects.create(
            site=self.site, zone=zone, identifier="CAM-OWNER-1", kind=Device.Kind.CAMERA,
        )
        Device.objects.create(
            site=self.site, zone=zone, identifier="HS-OWNER-1", kind=Device.Kind.HEAT_SENSOR,
        )
        self.client.force_login(self.owner)
        response = self.client.post(reverse("dashboards:configure_camera_stream", args=[self.site.pk]), {
            "device": str(camera.pk),
            "stream_type": Device.StreamType.MJPEG,
            "stream_url": "https://camera.example.test/live.mjpg",
        })
        self.assertRedirects(
            response,
            reverse("dashboards:owner_site_detail", args=[self.site.pk]),
            fetch_redirect_response=False,
        )
        camera.refresh_from_db()
        self.assertEqual(camera.stream_url, "https://camera.example.test/live.mjpg")
        self.assertEqual(camera.stream_type, Device.StreamType.MJPEG)

        page = self.client.get(reverse("dashboards:owner_site_detail", args=[self.site.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "https://camera.example.test/live.mjpg")
        self.assertContains(page, "48.5")
        self.assertContains(page, "latest readings saved in the database")
