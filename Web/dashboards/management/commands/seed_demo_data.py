import json
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from dashboards.models import (
    Alert,
    AuditEvent,
    DemoDataset,
    Device,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    IncidentHazard,
    ResponseTeam,
    Site,
    SiteVerification,
    Zone,
)
from dashboards.core.roles import ROLE_NAMES
from dashboards.sites.rules import is_critical_zone


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "demo_data.json"
DISPLAY_DATASET_KEYS = {
    "zone_templates", "critical_total", "prices", "sensors_per_board",
    "model_versions", "model_targets", "problem_stats", "steps", "hierarchy",
    "plans", "project_team",
}
RELATIONAL_DATASET_KEYS = {
    "sites", "zone_templates", "hazard_class_names", "critical_total", "prices",
    "sensors_per_board", "alerts", "station", "incidents", "teams", "incident_log",
    "station_analytics", "pending_verifications", "roles", "users", "hazard_classes",
    "model_versions", "model_targets", "platform_analytics", "problem_stats", "steps",
    "hierarchy", "plans", "project_team",
}


class Command(BaseCommand):
    help = "Load the relational demonstration scenario and display configuration into the database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow fixture-backed demo records to be written when DEBUG is False.",
        )

    def handle(self, *args, **options):
        # The fixture is intentionally for demonstrations; require an explicit
        # override before writing those records into a production-configured DB.
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed demonstration records with DEBUG=False. "
                "Pass --force only when you intentionally want sample data in this database."
            )
        if not FIXTURE.is_file():
            raise CommandError(f"Demo data fixture not found: {FIXTURE}")
        try:
            raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
            data = {item["key"]: item["payload"] for item in raw}
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise CommandError(f"Could not read demo data fixture: {exc}") from exc
        if RELATIONAL_DATASET_KEYS - data.keys():
            missing = ", ".join(sorted(RELATIONAL_DATASET_KEYS - data.keys()))
            raise CommandError(f"Demo fixture is missing required sections: {missing}")

        with transaction.atomic():
            self._seed_display_datasets(data)
            counts = self._seed_domain_records(data)
            for role in ROLE_NAMES:
                Group.objects.get_or_create(name=role)

        self.stdout.write(self.style.SUCCESS(
            "Seeded operational records: " + ", ".join(f"{name}={count}" for name, count in counts.items())
        ))
        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(DISPLAY_DATASET_KEYS)} display/config datasets and {len(ROLE_NAMES)} role groups."
        ))

    def _seed_display_datasets(self, data):
        for key in RELATIONAL_DATASET_KEYS - DISPLAY_DATASET_KEYS:
            DemoDataset.objects.filter(key=key).delete()
        for key in DISPLAY_DATASET_KEYS:
            DemoDataset.objects.update_or_create(key=key, defaults={"payload": data[key]})

    def _seed_domain_records(self, data):
        now = timezone.now()
        site_by_source_id = {}
        zone_by_source_site_and_name = {}
        counts = {}

        # Load the catalogue first so every material can reference a real class row.
        for hazard_data in data["hazard_classes"]:
            HazardClass.objects.update_or_create(
                name=hazard_data["name"],
                defaults={
                    "examples": hazard_data.get("examples", ""),
                    "note": hazard_data.get("note", ""),
                    "active": True,
                },
            )

        # Each operational entity is stored as a relational row, not a JSON blob.
        for source in data["sites"]:
            site, _ = Site.objects.update_or_create(
                demo_key=f"site:{source['id']}",
                defaults={
                    "name": source["name"],
                    "site_type": source["type"],
                    "camera_setup": "kit",
                    "address": source["address"],
                    "lat": source["lat"],
                    "lng": source["lng"],
                    "guard_post": source["guard_post"],
                    "status": source["status"],
                    "verification_status": Site.VerificationStatus.APPROVED,
                    "hazards_reviewed": source["hazards_reviewed"],
                },
            )
            site_by_source_id[source["id"]] = site
            for index, zone_data in enumerate(source["zones"], start=1):
                zone, _ = Zone.objects.update_or_create(
                    demo_key=f"zone:{source['id']}:{index}",
                    defaults={
                        "site": site,
                        "name": zone_data["name"],
                        "ignition": zone_data["ignition"],
                        "fuel": zone_data["fuel"],
                        "people": zone_data["people"],
                        "value": zone_data["value"],
                        "temperature": zone_data.get("temp"),
                        "offline": zone_data.get("offline", False),
                        "simulated": zone_data.get("simulated", False),
                    },
                )
                zone_by_source_site_and_name[(source["id"], zone.name)] = zone
                Device.objects.update_or_create(
                    demo_key=f"heat:{source['id']}:{index}",
                    defaults={
                        "site": site,
                        "zone": zone,
                        "identifier": f"HS-{source['id']}-{index}",
                        "kind": Device.Kind.HEAT_SENSOR,
                        "online": not zone.offline,
                        "last_seen": now if not zone.offline else None,
                    },
                )
                if is_critical_zone(
                    ignition=zone.ignition, fuel=zone.fuel, people=zone.people, value=zone.value,
                    threshold=data["critical_total"],
                ):
                    Device.objects.update_or_create(
                        demo_key=f"camera:{source['id']}:{index}",
                        defaults={
                            "site": site,
                            "zone": zone,
                            "identifier": f"CAM-{source['id']}-{index}",
                            "kind": Device.Kind.CAMERA,
                            "online": not zone.offline,
                            "last_seen": now if not zone.offline else None,
                        },
                    )
                else:
                    # If a fixture edit lowers a zone's risk, remove its old seeded camera.
                    Device.objects.filter(demo_key=f"camera:{source['id']}:{index}").delete()
            for index, hazard_data in enumerate(source["hazards"], start=1):
                zone = zone_by_source_site_and_name.get((source["id"], hazard_data["zone"]))
                Hazard.objects.update_or_create(
                    demo_key=f"hazard:{source['id']}:{index}",
                    defaults={
                        "site": site,
                        "zone": zone,
                        "material": hazard_data["material"],
                        "hazard_class": HazardClass.objects.get(name=hazard_data["hazard_class"]),
                        "quantity": hazard_data["quantity"],
                    },
                )
        counts["sites"] = len(site_by_source_id)
        counts["zones"] = Zone.objects.filter(demo_key__startswith="zone:").count()
        counts["hazards"] = Hazard.objects.filter(demo_key__startswith="hazard:").count()

        station_data = data["station"]
        station, _ = FireStation.objects.update_or_create(
            demo_key="station:main",
            defaults={
                "name": station_data["name"], "code": station_data["code"],
                "lat": station_data["lat"], "lng": station_data["lng"],
            },
        )

        alert_by_name_and_zone = {}
        alert_by_source_id = {}
        for source in data["alerts"]:
            site = site_by_source_id.get(source.get("site_id"))
            seconds_left = source.get("seconds_left", 0)
            detected_at = now - timedelta(seconds=max(0, 30 - seconds_left))
            alert, _ = Alert.objects.update_or_create(
                demo_key=f"alert:{source['id']}",
                defaults={
                    "site": site,
                    "site_name": source["site"],
                    "zone_name": source["zone"],
                    "detection": source["detection"],
                    "confidence": source.get("confidence"),
                    "temperature": source.get("temp"),
                    "temp_trend": source.get("temp_trend", ""),
                    "severity": source["severity"],
                    "spreading": source.get("spreading", False),
                    "status": source["status"],
                    "detected_at": detected_at,
                    "verification_deadline": now + timedelta(seconds=seconds_left) if source["status"] == Alert.Status.PENDING else None,
                    "guard_deadline": now + timedelta(seconds=source.get("guard_seconds_left", 60)) if source["status"] == Alert.Status.GUARD else None,
                    "camera": source.get("camera") or "",
                    "nearest_camera": source.get("nearest_camera") or "",
                    "verdict_label": source.get("verdict_by", ""),
                    "note": source.get("note", ""),
                },
            )
            alert_by_source_id[source["id"]] = alert
            alert_by_name_and_zone[(source["site"], source["zone"])] = alert
        counts["alerts"] = len(alert_by_source_id)

        incident_by_source_id = {}
        for source in data["incidents"]:
            site = next((item for item in site_by_source_id.values() if item.name == source["site"]), None)
            alert = alert_by_name_and_zone.get((source["site"], source["zone"]))
            incident_time = now - timedelta(minutes=source.get("minutes_since", 1))
            incident, _ = Incident.objects.update_or_create(
                demo_key=f"incident:{source['id']}",
                defaults={
                    "alert": alert,
                    "site": site,
                    "station": station,
                    "site_name": source["site"],
                    "incident_type": source["type"],
                    "zone_name": source["zone"],
                    "lat": source["lat"],
                    "lng": source["lng"],
                    "severity": source["severity"],
                    "spreading": source.get("spreading", False),
                    "status": Incident.Status.ACTIVE,
                    "source": source["source"],
                    "exits": source.get("exits", ""),
                    "created_at": incident_time,
                },
            )
            incident_by_source_id[source["id"]] = incident
            for index, hazard in enumerate(source.get("hazards", []), start=1):
                IncidentHazard.objects.update_or_create(
                    incident=incident,
                    material=hazard["material"],
                    defaults={
                        "hazard_class": hazard["hazard_class"],
                        "quantity": hazard["quantity"],
                        "zone_name": hazard["zone"],
                    },
                )
        counts["incidents"] = len(incident_by_source_id)

        # Preserve closed log entries too, even if they are no longer on the live board.
        for source in data["incident_log"]:
            if source["id"] in incident_by_source_id:
                continue
            site = next((item for item in site_by_source_id.values() if item.name == source["site"]), None)
            status = Incident.Status.CLOSED if source["status"].casefold() == "closed" else Incident.Status.ACTIVE
            incident, _ = Incident.objects.update_or_create(
                demo_key=f"incident:{source['id']}",
                defaults={
                    "site": site,
                    "station": station,
                    "site_name": source["site"],
                    "incident_type": "Historical incident",
                    "zone_name": source["zone"],
                    "lat": site.lat if site else station.lat,
                    "lng": site.lng if site else station.lng,
                    "severity": source["severity"],
                    "status": status,
                    "source": "Historical incident log",
                    "created_at": now - timedelta(days=1),
                    "closed_at": now if status == Incident.Status.CLOSED else None,
                },
            )
            incident_by_source_id[source["id"]] = incident
        counts["incidents"] = len(incident_by_source_id)

        for source in data["teams"]:
            assigned_incident = incident_by_source_id.get(source.get("incident"))
            ResponseTeam.objects.update_or_create(
                demo_key=f"team:{source['name']}",
                defaults={"station": station, "name": source["name"], "members": source["members"], "incident": assigned_incident},
            )
        counts["teams"] = ResponseTeam.objects.filter(demo_key__startswith="team:").count()

        for source in data["pending_verifications"]:
            submitted = now - timedelta(days=2 if "2 days" in source["submitted"] else 1 if "Yesterday" in source["submitted"] else 0)
            SiteVerification.objects.update_or_create(
                demo_key=f"verification:{source['id']}",
                defaults={
                    "kind": source["kind"], "name": source["name"], "detail": source["detail"],
                    "status": SiteVerification.Status.PENDING, "submitted_at": submitted,
                },
            )
        counts["verifications"] = SiteVerification.objects.filter(
            demo_key__startswith="verification:",
            status=SiteVerification.Status.PENDING,
        ).count()

        for source in data["incident_log"]:
            incident = incident_by_source_id.get(source["id"])
            if incident is None:
                continue
            events = source.get("timeline", [])
            for index, event_data in enumerate(events):
                event_time, label, description = event_data
                AuditEvent.objects.update_or_create(
                    demo_key=f"timeline:{source['id']}:{index}",
                    defaults={
                        "incident": incident,
                        "site": incident.site,
                        "alert": incident.alert,
                        "action": slugify(label).replace("-", "_"),
                        "from_status": "",
                        "to_status": label,
                        "details": {"label": label, "description": description, "time": event_time},
                        "created_at": incident.created_at + timedelta(seconds=index * 15),
                    },
                )
        counts["audit_events"] = AuditEvent.objects.filter(demo_key__startswith="timeline:").count()
        counts["devices"] = Device.objects.filter(demo_key__isnull=False).count()
        return counts
