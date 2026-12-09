from django.db import models

from apps.matching.rules import contains_excluded_term, matches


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
    personal_exclusions = models.TextField(
        blank=True, default="intern\ninterns\ninternship\ninternships"
    )

    unwanted_terms = models.TextField(blank=True, default="")

    def marks_unwanted(self, title, company_name):
        return any(
            contains_excluded_term(value, self.unwanted_terms)
            for value in (title, company_name)
        )

    def recommends(self, title, *, legacy_match=None):
        matched = (
            matches(title, self.personal) if legacy_match is None else legacy_match
        )
        return bool(
            matched and not contains_excluded_term(title, self.personal_exclusions)
        )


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
