"""Forms for creating a site and adding hazardous materials."""
import json

from django import forms


class SiteSubmissionForm(forms.Form):
    """Validate the complete site payload before any related rows are written."""

    name = forms.CharField(max_length=160)
    site_type = forms.CharField(max_length=80)
    camera_setup = forms.ChoiceField(choices=(("kit", "Camera kit"), ("own", "Own cameras")))
    address = forms.CharField(max_length=255)
    guard_post = forms.CharField(max_length=160, required=False)
    lat = forms.FloatField(min_value=-90, max_value=90)
    lng = forms.FloatField(min_value=-180, max_value=180)
    zones = forms.CharField(widget=forms.HiddenInput())

    def clean_zones(self):
        """Zones arrive as a JSON list of {name, ignition, fuel, people, value} objects."""
        raw = self.cleaned_data["zones"]
        try:
            zones = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise forms.ValidationError("Zone data must be valid JSON.") from exc
        if not isinstance(zones, list) or not zones or len(zones) > 40:
            raise forms.ValidationError("Add between 1 and 40 zones.")

        cleaned = []
        names = set()
        for item in zones:
            if not isinstance(item, dict):
                raise forms.ValidationError("Each zone must be an object.")
            raw_name = item.get("name")
            if not isinstance(raw_name, str):
                raise forms.ValidationError("Every zone needs a text name.")
            name = raw_name.strip()
            if not name or len(name) > 160 or name.casefold() in names:
                raise forms.ValidationError("Zone names must be unique and between 1 and 160 characters.")
            names.add(name.casefold())
            zone = {"name": name}
            for factor in ("ignition", "fuel", "people", "value"):
                score = item.get(factor)
                # Reject bools and floats instead of silently coercing them to integers.
                if type(score) is not int or score not in (1, 2, 3):
                    raise forms.ValidationError("Every risk factor must be an integer from 1 to 3.")
                zone[factor] = score
            cleaned.append(zone)
        return cleaned


class HazardForm(forms.Form):
    """Validate a material record before sites.actions.add_hazard checks its zone and class."""

    material = forms.CharField(max_length=120)
    hazard_class = forms.CharField(max_length=80)
    quantity = forms.CharField(max_length=80)
    zone = forms.CharField(max_length=160)

    def clean_material(self):
        return self.cleaned_data["material"].strip()

    def clean_quantity(self):
        return self.cleaned_data["quantity"].strip()
