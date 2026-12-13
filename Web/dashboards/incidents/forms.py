"""Forms on the dispatch board."""
from django import forms

from ..models import Incident


class IncidentUpdateForm(forms.Form):
    """A short message shared with everyone working the incident."""

    message = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2, "class": "field"}))

    def clean_message(self):
        return self.cleaned_data["message"].strip()


class IncidentCloseoutForm(forms.Form):
    """The outcome and summary an officer records when closing an incident."""

    outcome = forms.ChoiceField(choices=Incident.Outcome.choices)
    summary = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 3, "class": "field"}))
    after_action_notes = forms.CharField(
        max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 3, "class": "field"}),
    )

    def clean_summary(self):
        return self.cleaned_data["summary"].strip()

    def clean_after_action_notes(self):
        return self.cleaned_data["after_action_notes"].strip()
