import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from django import forms
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth import get_user_model

from .models import Device, DeviceMaintenance, FireStation, Incident, Site
from .permissions import ROLE_NAMES


MAX_OWNER_DOCUMENT_SIZE = 5 * 1024 * 1024
OWNER_DOCUMENT_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}


def validate_owner_document(upload):
    """Accept small PDF/JPEG/PNG business documents with matching file signatures."""
    extension = Path(upload.name).suffix.lower()
    if extension not in OWNER_DOCUMENT_EXTENSIONS:
        raise forms.ValidationError("Upload a PDF, JPG, or PNG file.")
    if upload.size > MAX_OWNER_DOCUMENT_SIZE:
        raise forms.ValidationError("The supporting document must be 5 MB or smaller.")
    signature = upload.read(8)
    upload.seek(0)
    valid = (
        (extension == ".pdf" and signature.startswith(b"%PDF-"))
        or (extension in {".jpg", ".jpeg"} and signature.startswith(b"\xff\xd8\xff"))
        or (extension == ".png" and signature.startswith(b"\x89PNG\r\n\x1a\n"))
    )
    if not valid:
        raise forms.ValidationError("The file contents do not match the selected document type.")


class InviteUserForm(forms.Form):
    """Choose an app role and any station/site scope before sending account setup."""

    email = forms.EmailField(max_length=254)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    role = forms.ChoiceField()
    station = forms.ModelChoiceField(queryset=FireStation.objects.none(), required=False)
    site = forms.ModelChoiceField(queryset=Site.objects.none(), required=False)

    def __init__(self, *args, allow_platform_admin=False, **kwargs):
        super().__init__(*args, **kwargs)
        role_choices = [role for role in ROLE_NAMES if allow_platform_admin or role != "Platform admin"]
        self.fields["role"].choices = [(role, role) for role in role_choices]
        self.fields["station"].queryset = FireStation.objects.order_by("name")
        self.fields["site"].queryset = Site.objects.order_by("name")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "field")
        self.allow_platform_admin = allow_platform_admin

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role == "Platform admin" and not self.allow_platform_admin:
            self.add_error("role", "Only a superuser can invite a platform administrator.")
        if role in ("Station officer", "Firefighter") and not cleaned.get("station"):
            self.add_error("station", "Choose the fire station for this account.")
        if role == "Security guard" and not cleaned.get("site"):
            self.add_error("site", "Choose the site this guard will cover.")
        if role not in ("Station officer", "Firefighter"):
            cleaned["station"] = None
        if role != "Security guard":
            cleaned["site"] = None
        return cleaned


class InviteFirefighterForm(forms.Form):
    """Collect a firefighter's contact details; the officer's station is assigned server-side."""

    email = forms.EmailField(max_length=254)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "field")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_first_name(self):
        return self.cleaned_data["first_name"].strip()

    def clean_last_name(self):
        return self.cleaned_data["last_name"].strip()


class InviteSecurityGuardForm(InviteFirefighterForm):
    """Collect a guard's contact details for an owner-authorized site invitation."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field_id in (
            ("email", "guard-email"),
            ("first_name", "guard-first-name"),
            ("last_name", "guard-last-name"),
        ):
            self.fields[field_name].widget.attrs["id"] = field_id


class CameraStreamForm(forms.Form):
    """Save a browser-compatible camera stream URL for one camera at the owner's site."""

    device = forms.ModelChoiceField(queryset=Device.objects.none())
    stream_type = forms.ChoiceField(choices=Device.StreamType.choices)
    stream_url = forms.URLField(max_length=1000, required=False)

    def __init__(self, site, *args, require_https=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["device"].queryset = Device.objects.filter(
            site=site, kind=Device.Kind.CAMERA,
        ).select_related("zone").order_by("identifier")
        self.require_https = require_https
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "field")
            field.widget.attrs["id"] = {
                "device": "camera-device",
                "stream_type": "camera-stream-type",
                "stream_url": "camera-stream-url",
            }[name]

    def clean_stream_url(self):
        value = self.cleaned_data["stream_url"].strip()
        if not value:
            return ""
        try:
            parts = urlsplit(value)
            hostname = parts.hostname
        except ValueError as exc:
            raise forms.ValidationError("Enter a valid camera stream URL.") from exc
        if parts.scheme not in ("http", "https") or not hostname:
            raise forms.ValidationError("Use a browser-compatible HTTP or HTTPS stream URL.")
        if parts.username or parts.password or parts.fragment:
            raise forms.ValidationError("Do not include credentials or a URL fragment in the stream address.")
        if self.require_https and parts.scheme != "https":
            raise forms.ValidationError("This secure page requires an HTTPS camera stream.")
        return value


class DeviceMaintenanceForm(forms.Form):
    """Log a device inspection or repair for one site the owner manages."""

    device = forms.ModelChoiceField(queryset=Device.objects.none())
    kind = forms.ChoiceField(choices=DeviceMaintenance.Kind.choices)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, site, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["device"].queryset = Device.objects.filter(site=site).order_by("identifier")
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "field")
            field.widget.attrs.setdefault("id", f"maintenance-{name}")

    def clean_notes(self):
        return self.cleaned_data["notes"].strip()


class IncidentUpdateForm(forms.Form):
    message = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2, "class": "field"}))

    def clean_message(self):
        return self.cleaned_data["message"].strip()


class IncidentCloseoutForm(forms.Form):
    outcome = forms.ChoiceField(choices=Incident.Outcome.choices)
    summary = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 3, "class": "field"}))
    after_action_notes = forms.CharField(
        max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 3, "class": "field"}),
    )

    def clean_summary(self):
        return self.cleaned_data["summary"].strip()

    def clean_after_action_notes(self):
        return self.cleaned_data["after_action_notes"].strip()


class OwnerSignupForm(forms.Form):
    """Collect owner registration and optional business verification information."""

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(max_length=254)
    organization_name = forms.CharField(max_length=160)
    phone = forms.CharField(max_length=40, required=False)
    verification_document = forms.FileField(
        required=False, validators=[validate_owner_document],
        help_text="Optional. PDF, JPG, or PNG, up to 5 MB.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "field")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_first_name(self):
        return self.cleaned_data["first_name"].strip()

    def clean_last_name(self):
        return self.cleaned_data["last_name"].strip()

    def clean_organization_name(self):
        return self.cleaned_data["organization_name"].strip()

    def clean_phone(self):
        return self.cleaned_data["phone"].strip()


class AccountSetupForm(SetPasswordForm):
    """Let the invited person choose a username/password and finish their profile."""

    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    organization_name = forms.CharField(max_length=160, required=False)
    phone = forms.CharField(max_length=40, required=False)
    verification_document = forms.FileField(
        required=False, validators=[validate_owner_document],
        help_text="Optional. PDF, JPG, or PNG, up to 5 MB.",
    )

    def __init__(self, user, *args, owner_account=False, **kwargs):
        super().__init__(user, *args, **kwargs)
        username_model_field = get_user_model()._meta.get_field("username")
        self.fields["username"].validators = username_model_field.validators
        if not owner_account:
            self.fields.pop("organization_name")
            self.fields.pop("phone")
            self.fields.pop("verification_document")
        else:
            self.fields["organization_name"].required = True
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "field")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        User = get_user_model()
        if User.objects.filter(username__iexact=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("That username is already in use.")
        return username

    def clean_first_name(self):
        return self.cleaned_data["first_name"].strip()

    def clean_last_name(self):
        return self.cleaned_data["last_name"].strip()

    def clean_organization_name(self):
        return self.cleaned_data.get("organization_name", "").strip()

    def clean_phone(self):
        return self.cleaned_data.get("phone", "").strip()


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
    relay_address = forms.CharField(max_length=120, required=False)
    alarm_location = forms.CharField(max_length=160, required=False)
    floor_plan = forms.FileField(required=False)

    FLOOR_PLAN_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
    FLOOR_PLAN_MAX_BYTES = 5 * 1024 * 1024

    def clean_relay_address(self):
        value = self.cleaned_data["relay_address"].strip()
        # An IPv4/IPv6 address or a host name, optionally with a port.
        if value and not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", value):
            raise forms.ValidationError("Enter the relay's IP address, for example 192.168.1.50.")
        return value

    def clean_floor_plan(self):
        upload = self.cleaned_data.get("floor_plan")
        if not upload:
            return None
        if Path(upload.name).suffix.lower() not in self.FLOOR_PLAN_TYPES:
            raise forms.ValidationError("The floor plan must be a PNG, JPG, WEBP or PDF file.")
        if upload.size > self.FLOOR_PLAN_MAX_BYTES:
            raise forms.ValidationError("The floor plan must be 5 MB or smaller.")
        return upload

    def clean_zones(self):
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
    """Validate a material record before the service checks its zone and catalogue row."""

    material = forms.CharField(max_length=120)
    hazard_class = forms.CharField(max_length=80)
    quantity = forms.CharField(max_length=80)
    zone = forms.CharField(max_length=160)

    def clean_material(self):
        return self.cleaned_data["material"].strip()

    def clean_quantity(self):
        return self.cleaned_data["quantity"].strip()
