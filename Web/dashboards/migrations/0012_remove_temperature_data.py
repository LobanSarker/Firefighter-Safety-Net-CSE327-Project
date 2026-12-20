"""Remove the data that belonged to temperature sensors (fire is now seen by the camera AI only).

1. Delete every heat-sensor device (identifiers HS-<site>-<zone>).
2. Delete "heat only" alerts: they came from a heat sensor, with no camera behind them.
3. Update the stored settings (DemoDataset): the price book loses the heat-sensor and
   sensor-board prices, "sensors_per_board" goes, and the home page texts stop
   mentioning heat sensors and temperatures.

The columns themselves are dropped in 0013. Going backwards is not supported: deleted
devices and texts cannot be rebuilt.
"""
import json

from django.db import migrations

# Price of one AI camera (ESP32-CAM) in taka; it replaces "camera_node" (ESP32-CAM + DS18B20).
CAMERA_PRICE = 1100

# Old text -> new text in the home page settings (steps, hierarchy, plans).
TEXT_CHANGES = {
    "AI watches the IP camera feed and a heat sensor; together they confirm a fire.":
        "AI watches every camera feed and spots fire or smoke within seconds.",
    "Our Safety Control Room operator checks the snapshot, live feed and temperature within 30 s.":
        "Our Safety Control Room operator checks the snapshot and live feed, then confirms or dismisses it.",
    "AI (camera + heat)": "AI (camera)",
    "Detects fire; sends snapshot and temperature to the control room":
        "Detects fire or smoke; sends the snapshot to the control room",
    "Checks snapshot, feed and temperature; marks False alarm or Confirmed":
        "Checks snapshot and live feed; marks False alarm or Confirmed",
    "2 cameras + heat sensors": "2 AI cameras",
    "10 cameras + sensors": "10 AI cameras",
}


def remove_temperature_data(apps, schema_editor):
    Device = apps.get_model("dashboards", "Device")
    Alert = apps.get_model("dashboards", "Alert")
    DemoDataset = apps.get_model("dashboards", "DemoDataset")

    Device.objects.filter(kind="heat_sensor").delete()
    Alert.objects.filter(detection="heat_only").delete()

    prices = DemoDataset.objects.filter(key="prices").first()
    if prices is not None:
        old = prices.payload or {}
        prices.payload = {
            "camera": CAMERA_PRICE,
            "guard_box": old.get("guard_box", 800),
            "cables": old.get("cables", 2000),
        }
        prices.save(update_fields=["payload"])
    DemoDataset.objects.filter(key="sensors_per_board").delete()

    for row in DemoDataset.objects.filter(key__in=("steps", "hierarchy", "plans")):
        text = json.dumps(row.payload, ensure_ascii=False)
        for old_text, new_text in TEXT_CHANGES.items():
            text = text.replace(old_text, new_text)
        row.payload = json.loads(text)
        row.save(update_fields=["payload"])


class Migration(migrations.Migration):

    dependencies = [
        ("dashboards", "0011_chat_message"),
    ]

    operations = [
        migrations.RunPython(remove_temperature_data, migrations.RunPython.noop),
    ]
