from django.db import models


class ScanRun(models.Model):
    source = models.ForeignKey(
        "sources.Source", on_delete=models.CASCADE, related_name="runs"
    )
    started_at = models.DateTimeField()
    status = models.CharField(max_length=40)
    pages = models.PositiveIntegerField(default=0)
    jobs_found = models.PositiveIntegerField(null=True)
    new_jobs = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    detail_errors = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "started_at"], name="unique_source_scan"
            )
        ]
