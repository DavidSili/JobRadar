from django.db import models


class Job(models.Model):
    source = models.ForeignKey(
        "sources.Source", on_delete=models.CASCADE, related_name="jobs"
    )
    key = models.TextField()
    url = models.URLField(max_length=2000)
    title = models.TextField()
    body = models.TextField(blank=True)
    location = models.TextField(blank=True)
    first_seen = models.DateTimeField(db_index=True)
    relevant = models.BooleanField(default=False)
    relevant_ivana = models.BooleanField(default=False)
    detail_complete = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "key"], name="unique_source_job")
        ]
        ordering = ["-first_seen", "-pk"]
