from django.contrib import admin

from apps.companies.models import Company
from apps.scraping.models import ScanRun
from apps.sources.models import MatchingRules, Source

admin.site.register([Company, Source, MatchingRules, ScanRun])
