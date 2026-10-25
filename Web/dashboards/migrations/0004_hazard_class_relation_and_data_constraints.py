from django.db import migrations, models
import django.db.models.deletion


def populate_hazard_class_relation(apps, schema_editor):
    """Convert existing text labels into protected HazardClass foreign keys."""
    Hazard = apps.get_model("dashboards", "Hazard")
    HazardClass = apps.get_model("dashboards", "HazardClass")
    database = schema_editor.connection.alias

    for hazard in Hazard.objects.using(database).all().iterator():
        hazard_class, _ = HazardClass.objects.using(database).get_or_create(
            name=hazard.hazard_class,
        )
        hazard.hazard_class_ref_id = hazard_class.pk
        hazard.save(using=database, update_fields=("hazard_class_ref",))


def restore_hazard_class_label(apps, schema_editor):
    """Restore labels if this migration is rolled back."""
    Hazard = apps.get_model("dashboards", "Hazard")
    HazardClass = apps.get_model("dashboards", "HazardClass")
    database = schema_editor.connection.alias

    for hazard in Hazard.objects.using(database).all().iterator():
        hazard_class = HazardClass.objects.using(database).filter(
            pk=hazard.hazard_class_ref_id,
        ).first()
        if hazard_class is not None:
            hazard.hazard_class = hazard_class.name
            hazard.save(using=database, update_fields=("hazard_class",))


class Migration(migrations.Migration):
    dependencies = [
        ("dashboards", "0003_alert_alert_guard_deadline_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="hazard",
            name="hazard_class_ref",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="materials",
                to="dashboards.hazardclass",
            ),
        ),
        # Keep the old column temporarily nullable so reverse migration can restore it.
        migrations.AlterField(
            model_name="hazard",
            name="hazard_class",
            field=models.CharField(max_length=80, null=True),
        ),
        migrations.RunPython(
            populate_hazard_class_relation,
            restore_hazard_class_label,
        ),
        migrations.RemoveField(
            model_name="hazard",
            name="hazard_class",
        ),
        migrations.RenameField(
            model_name="hazard",
            old_name="hazard_class_ref",
            new_name="hazard_class",
        ),
        migrations.AlterField(
            model_name="hazard",
            name="hazard_class",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="materials",
                to="dashboards.hazardclass",
            ),
        ),
        migrations.AddConstraint(
            model_name="site",
            constraint=models.CheckConstraint(
                condition=models.Q(lat__gte=-90, lat__lte=90, lng__gte=-180, lng__lte=180),
                name="site_coordinates_in_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="zone",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ignition__gte=1, ignition__lte=3, fuel__gte=1, fuel__lte=3,
                    people__gte=1, people__lte=3, value__gte=1, value__lte=3,
                ),
                name="zone_risk_scores_in_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="incident",
            constraint=models.CheckConstraint(
                condition=models.Q(lat__gte=-90, lat__lte=90, lng__gte=-180, lng__lte=180),
                name="incident_coordinates_in_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="alert",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(confidence__isnull=True)
                    | models.Q(confidence__gte=0, confidence__lte=1)
                ),
                name="alert_confidence_in_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="responseteam",
            constraint=models.CheckConstraint(
                condition=models.Q(members__gte=1, members__lte=50),
                name="team_member_count_in_range",
            ),
        ),
    ]
