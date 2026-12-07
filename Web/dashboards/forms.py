import json
from pathlib import Path
from urllib.parse import urlsplit

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator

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


class NewAccountForm(forms.Form):
    """Shared fields for every form that creates an account with a password.

    No emails are sent: whoever fills in this form chooses the username and
    password and passes them on to the new user. Subclasses add the role,
    station/site or owner details they need.
    """

    username = forms.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    password1 = forms.CharField(
        label="Password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    email = forms.EmailField(max_length=254, required=False)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "field")
        # Stop browsers from auto-filling the signed-in person's own username here.
        self.fields["username"].widget.attrs.setdefault("autocomplete", "off")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That username is already in use.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account already uses that email address.")
        return email

    def clean_first_name(self):
        return self.cleaned_data["first_name"].strip()

    def clean_last_name(self):
        return self.cleaned_data["last_name"].strip()

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two passwords do not match.")
        elif password1:
            # Apply settings.AUTH_PASSWORD_VALIDATORS (length, too common, all digits,
            # too similar to the username/name/email). The user object is only
            # used for the similarity check and is never saved here.
            unsaved_user = get_user_model()(
                username=cleaned.get("username", ""),
                email=cleaned.get("email", ""),
                first_name=cleaned.get("first_name", ""),
                last_name=cleaned.get("last_name", ""),
            )
            try:
                validate_password(password1, user=unsaved_user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned


class CreateUserForm(NewAccountForm):
    """Platform admin: create an account of any role, with its station/site scope."""

    role = forms.ChoiceField()
    station = forms.ModelChoiceField(queryset=FireStation.objects.none(), required=False)
    site = forms.ModelChoiceField(queryset=Site.objects.none(), required=False)

    def __init__(self, *args, allow_platform_admin=False, **kwargs):
        super().__init__(*args, **kwargs)
        # Only a superuser may create another platform admin.
        role_choices = [role for role in ROLE_NAMES if allow_platform_admin or role != "Platform admin"]
        self.fields["role"].choices = [(role, role) for role in role_choices]
        self.fields["station"].queryset = FireStation.objects.order_by("name")
        self.fields["site"].queryset = Site.objects.order_by("name")
        self.allow_platform_admin = allow_platform_admin

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role == "Platform admin" and not self.allow_platform_admin:
            self.add_error("role", "Only a superuser can create a platform administrator.")
        if role in ("Station officer", "Firefighter") and not cleaned.get("station"):
            self.add_error("station", "Choose the fire station for this account.")
        if role == "Security guard" and not cleaned.get("site"):
            self.add_error("site", "Choose the site this guard will cover.")
        # Drop a station/site that does not belong to the chosen role.
        if role not in ("Station officer", "Firefighter"):
            cleaned["station"] = None
        if role != "Security guard":
            cleaned["site"] = None
        return cleaned


class AddFirefighterForm(NewAccountForm):
    """Station officer: add a firefighter. The officer's station is set server-side."""

    def __init__(self, *args, **kwargs):
        # HTML ids like "firefighter-username" so labels stay unique on the dispatch page.
        kwargs.setdefault("auto_id", "firefighter-%s")
        super().__init__(*args, **kwargs)


class AddSecurityGuardForm(NewAccountForm):
    """Owner / manager: add a guard to one of their sites (the site comes from the URL)."""

    def __init__(self, *args, **kwargs):
        # HTML ids like "guard-username" so labels stay unique on the site page.
        kwargs.setdefault("auto_id", "guard-%s")
        super().__init__(*args, **kwargs)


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


class OwnerSignupForm(NewAccountForm):
    """Public sign-up for an owner / manager.

    The owner picks their own username and password and can sign in right away.
    Business details and the supporting document are stored on OwnerProfile so
    the platform admin can review them.
    """

    organization_name = forms.CharField(max_length=160)
    phone = forms.CharField(max_length=40, required=False)
    verification_document = forms.FileField(
        required=False, validators=[validate_owner_document],
        help_text="Optional. PDF, JPG, or PNG, up to 5 MB.",
    )

    # Order the fields as they appear on the sign-up page.
    field_order = [
        "first_name", "last_name", "email", "organization_name", "phone",
        "username", "password1", "password2", "verification_document",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Owners must give a name and a contact email; staff accounts need neither.
        self.fields["first_name"].required = True
        self.fields["email"].required = True

    def clean_organization_name(self):
        return self.cleaned_data["organization_name"].strip()

    def clean_phone(self):
        return self.cleaned_data["phone"].strip()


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
