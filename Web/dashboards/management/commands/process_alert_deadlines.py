from django.core.management.base import BaseCommand

from dashboards.alerts.deadlines import process_alert_deadlines


class Command(BaseCommand):
    help = "Apply expired operator-verification and guard-cancel deadlines."

    def handle(self, *args, **options):
        processed = process_alert_deadlines()
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} expired alert(s)."))
