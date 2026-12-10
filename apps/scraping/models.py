from django.db import models


class ScrapeBatch(models.Model):
    class Trigger(models.TextChoices):
        STARTUP = "startup", "Pokretanje workera"
        SCHEDULED = "scheduled", "Zakazano"
        MANUAL = "manual", "Ručno"
        HISTORICAL = "historical", "Istorija po danu"

    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    trigger = models.CharField(max_length=10, choices=Trigger.choices)
    status = models.CharField(max_length=12, default="running")
    historical_date = models.DateField(null=True, blank=True, unique=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ("-started_at", "-pk")
        verbose_name = "izveštaj scrapinga"
        verbose_name_plural = "Objedinjeni izveštaji scrapinga"

    def __str__(self):
        from django.utils import timezone

        return timezone.localtime(self.started_at).strftime("%d.%m.%Y. %H:%M")


class ScanRun(models.Model):
    batch = models.ForeignKey(
        ScrapeBatch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="runs",
    )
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
