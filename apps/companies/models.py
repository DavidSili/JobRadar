from django.db import models


class Company(models.Model):
    website = models.URLField(max_length=1000, unique=True)
    name = models.CharField(max_length=200)
    sector = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.name
