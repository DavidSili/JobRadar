from django.db import models


class Job(models.Model):
    class Tracking(models.TextChoices):
        UNTRACKED = "untracked", "Bez oznake"
        APPLIED = "applied", "Aplicirao sam"
        DISMISSED = "dismissed", "Ne interesuje me"

    source = models.ForeignKey(
        "sources.Source", on_delete=models.CASCADE, related_name="jobs"
    )
    key = models.TextField()
    url = models.URLField(max_length=2000)
    title = models.TextField()
    body = models.TextField(blank=True)
    body_html = models.TextField(blank=True)
    location = models.TextField(blank=True)
    shift = models.TextField(blank=True)
    employment_type = models.TextField(blank=True)
    work_mode = models.TextField(blank=True)
    flexible_hours = models.TextField(blank=True)
    metadata_checked = models.BooleanField(default=False)
    first_seen = models.DateTimeField(db_index=True)
    is_active = models.BooleanField(default=True)
    unwanted = models.BooleanField(default=False)
    tracking = models.CharField(
        max_length=10, choices=Tracking.choices, default=Tracking.UNTRACKED
    )
    relevant = models.BooleanField(default=False)
    relevant_people = models.ManyToManyField(
        "sources.Person", blank=True, related_name="relevant_jobs"
    )
    detail_complete = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "key"], name="unique_source_job")
        ]
        ordering = ["-first_seen", "-pk"]
