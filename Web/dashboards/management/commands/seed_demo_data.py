import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from dashboards.models import DemoDataset


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "demo_data.json"


class Command(BaseCommand):
    help = "Load or refresh the fictional demonstration records for every dashboard."

    def handle(self, *args, **options):
        if not FIXTURE.is_file():
            raise CommandError(f"Demo data fixture not found: {FIXTURE}")

        try:
            datasets = json.loads(FIXTURE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Could not read demo data fixture: {exc}") from exc

        for item in datasets:
            DemoDataset.objects.update_or_create(
                key=item["key"],
                defaults={"payload": item["payload"]},
            )

        self.stdout.write(
            self.style.SUCCESS(f"Loaded {len(datasets)} demonstration datasets into the database.")
        )
