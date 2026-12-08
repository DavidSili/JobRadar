from django.core.management.base import BaseCommand

from apps.scraping.service import check_sources


class Command(BaseCommand):
    help = "Check career sites with the existing Playwright rules."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--company")

    def handle(self, *args, force, company, **options):
        check_sources(force=force, company=company)
