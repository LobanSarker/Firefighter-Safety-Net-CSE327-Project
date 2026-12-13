"""Account forms: every form that creates a user with a password.

They check the username/email are free and the password passes Django's password
rules. accounts/actions.py then saves the account.
"""
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator

from ..core.roles import ROLE_NAMES, STATION_ROLES, Role
from ..models import FireStation, Site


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
        role_choices = [role for role in ROLE_NAMES if allow_platform_admin or role != Role.PLATFORM_ADMIN]
        self.fields["role"].choices = [(role, role) for role in role_choices]
        self.fields["station"].queryset = FireStation.objects.order_by("name")
        self.fields["site"].queryset = Site.objects.order_by("name")
        self.allow_platform_admin = allow_platform_admin

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role == Role.PLATFORM_ADMIN and not self.allow_platform_admin:
            self.add_error("role", "Only a superuser can create a platform administrator.")
        if role in STATION_ROLES and not cleaned.get("station"):
            self.add_error("station", "Choose the fire station for this account.")
        if role == Role.SECURITY_GUARD and not cleaned.get("site"):
            self.add_error("site", "Choose the site this guard will cover.")
        # Drop a station/site that does not belong to the chosen role.
        if role not in STATION_ROLES:
            cleaned["station"] = None
        if role != Role.SECURITY_GUARD:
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

