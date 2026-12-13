"""Forms on the owner's site page for a site's devices."""
from urllib.parse import urlsplit

from django import forms

from ..models import Device, DeviceMaintenance


class CameraStreamForm(forms.Form):
    """Save a browser-compatible camera stream URL for one camera at the owner's site."""

    device = forms.ModelChoiceField(queryset=Device.objects.none())
    stream_type = forms.ChoiceField(choices=Device.StreamType.choices)
    stream_url = forms.URLField(max_length=1000, required=False)

    def __init__(self, site, *args, require_https=False, **kwargs):
        super().__init__(*args, **kwargs)
        # Only this site's cameras can be chosen, so another owner's device cannot be edited.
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
