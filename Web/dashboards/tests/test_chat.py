"""Chat between a site (guards, owners) and its fire station (station officers).

Uses the demo data: every demo site is served by Lalbagh Fire Station, where "officer"
works. "guard" and "owner" belong to Karim Traders' two sites; "guard2" to Sunrise School.
"""
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from ..models import AuditEvent, ChatMessage, Site

PASSWORD = "demo1234"


@override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False, PROCESS_DEADLINES_ON_REQUEST=False)
class ChatTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", verbosity=0, stdout=StringIO())
        call_command("setup_demo_accounts", stdout=StringIO())
        User = get_user_model()
        cls.guard = User.objects.get(username="guard")
        cls.owner = User.objects.get(username="owner")
        cls.officer = User.objects.get(username="officer")
        cls.firefighter = User.objects.get(username="firefighter")
        cls.other_guard = User.objects.get(username="guard2")
        cls.store = Site.objects.get(demo_key="site:3")    # Karim General Store
        cls.school = Site.objects.get(demo_key="site:1")   # Sunrise School

    def url(self, site):
        return reverse("dashboards:api_chat_messages", args=[site.pk])

    def browser(self, user):
        client = Client()
        client.force_login(user)
        return client

    def send(self, user, site, body):
        return self.browser(user).post(self.url(site), {"body": body}, content_type="application/json")

    # ---------- sending and reading ----------

    def test_guard_and_officer_talk_in_the_same_conversation(self):
        response = self.send(self.guard, self.store, "Smoke smell near the back storeroom.")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["message"]["side"], "site")

        reply = self.send(self.officer, self.store, "A team is on standby. Keep us posted.")
        self.assertEqual(reply.status_code, 201, reply.content)
        self.assertEqual(reply.json()["message"]["side"], "station")

        # The owner of the same site sees both messages, oldest first.
        messages = self.browser(self.owner).get(self.url(self.store)).json()["messages"]
        self.assertEqual([m["body"] for m in messages], [
            "Smoke smell near the back storeroom.", "A team is on standby. Keep us posted.",
        ])
        self.assertTrue(AuditEvent.objects.filter(action="chat_message_sent", site=self.store).exists())

    def test_after_returns_only_newer_messages(self):
        first = self.send(self.guard, self.store, "One").json()["message"]
        self.send(self.officer, self.store, "Two")
        newer = self.browser(self.guard).get(self.url(self.store), {"after": first["id"]}).json()["messages"]
        self.assertEqual([m["body"] for m in newer], ["Two"])

    def test_empty_and_too_long_messages_are_refused(self):
        self.assertEqual(self.send(self.guard, self.store, "   ").status_code, 400)
        self.assertEqual(self.send(self.guard, self.store, "x" * 1001).status_code, 400)
        self.assertFalse(ChatMessage.objects.exists())

    def test_message_text_is_shown_as_plain_text(self):
        self.send(self.guard, self.store, "<script>alert(1)</script>")
        page = self.browser(self.officer).get(reverse("dashboards:messages"), {"site": self.store.pk})
        self.assertNotContains(page, "<script>alert(1)</script>")
        self.assertContains(page, "&lt;script&gt;alert(1)&lt;/script&gt;")

    # ---------- who may see what ----------

    def test_guards_and_owners_only_see_their_own_sites(self):
        self.assertEqual(self.send(self.other_guard, self.store, "Not my site").status_code, 404)
        self.assertEqual(self.browser(self.other_guard).get(self.url(self.store)).status_code, 404)
        self.assertEqual(self.send(self.owner, self.school, "Not my site").status_code, 404)

    def test_firefighters_and_operators_cannot_use_the_chat(self):
        self.assertEqual(self.send(self.firefighter, self.store, "Hello").status_code, 403)
        operator = get_user_model().objects.get(username="operator")
        self.assertEqual(self.browser(operator).get(reverse("dashboards:messages")).status_code, 403)

    def test_officer_lists_every_site_the_station_serves(self):
        page = self.browser(self.officer).get(reverse("dashboards:messages"))
        self.assertEqual(page.status_code, 200)
        names = {row["site"] for row in page.context["conversations"]}
        self.assertEqual(names, set(Site.objects.filter(demo_key__startswith="site:").values_list("name", flat=True)))

    def test_conversation_waiting_for_an_answer_is_marked_new(self):
        self.send(self.guard, self.store, "Are you receiving this?")
        rows = self.browser(self.officer).get(reverse("dashboards:messages")).context["conversations"]
        self.assertEqual(rows[0]["site_id"], self.store.pk)  # newest conversation on top
        self.assertTrue(rows[0]["waiting"])

    # ---------- page without JavaScript, and the mobile app ----------

    def test_form_post_without_javascript_sends_and_returns_to_the_conversation(self):
        response = self.browser(self.guard).post(
            reverse("dashboards:send_message", args=[self.store.pk]), {"body": "Sent from the form"},
        )
        self.assertRedirects(response, f"{reverse('dashboards:messages')}?site={self.store.pk}")
        self.assertTrue(ChatMessage.objects.filter(body="Sent from the form", site=self.store).exists())

    def test_app_sends_with_its_token_and_reads_chats_in_the_state(self):
        token = Client().post(
            reverse("dashboards:api_mobile_login"), {"username": "guard", "password": PASSWORD},
            content_type="application/json",
        ).json()["token"]
        app = Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Bearer {token}")
        sent = app.post(self.url(self.store), {"body": "From the phone"}, content_type="application/json")
        self.assertEqual(sent.status_code, 201, sent.content)

        chats = app.get(reverse("dashboards:api_mobile_state")).json()["chats"]
        store_chat = next(chat for chat in chats if chat["site_id"] == self.store.pk)
        self.assertEqual(store_chat["messages"][-1]["body"], "From the phone")
        self.assertTrue(store_chat["messages"][-1]["mine"])
        self.assertEqual({chat["site_id"] for chat in chats}, {self.store.pk, Site.objects.get(demo_key="site:2").pk})
