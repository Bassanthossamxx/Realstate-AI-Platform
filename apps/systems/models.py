from django.conf import settings
from django.db import models


class SearchHistory(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="search_history",
        blank=True,
        null=True,
    )
    ip_address = models.CharField(max_length=45, blank=True)
    query = models.CharField(max_length=255)
    filters = models.JSONField(blank=True, null=True)
    results_units = models.PositiveIntegerField(default=0)
    results_projects = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Search '{self.query}'"
