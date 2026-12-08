from django.db import models


class Source(models.Model):
    company = models.OneToOneField(
        "companies.Company", on_delete=models.CASCADE, related_name="source"
    )
    options = models.JSONField(default=dict, blank=True)
    career_url = models.URLField(max_length=2000, blank=True)
    enabled = models.BooleanField(default=True)
    status = models.CharField(max_length=40, default="pending")
    error = models.TextField(blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return str(self.company)


class MatchingRules(models.Model):
    personal = models.TextField(blank=True)


class Person(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    pattern = models.TextField(blank=True)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ("name", "pk")
        verbose_name_plural = "Osobe za relevantnost"

    def __str__(self):
        return self.name
