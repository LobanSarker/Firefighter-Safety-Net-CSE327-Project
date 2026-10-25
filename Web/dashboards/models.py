from django.db import models


class DemoDataset(models.Model):
    """A named, editable JSON dataset used by the frontend demo dashboards."""

    key = models.SlugField(max_length=80, unique=True)
    payload = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("key",)
        verbose_name = "demo dataset"
        verbose_name_plural = "demo datasets"

    def __str__(self):
        return self.key
