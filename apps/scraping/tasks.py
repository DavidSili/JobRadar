from celery import shared_task

from apps.scraping.service import check_sources as run_checks


@shared_task
def check_sources():
    run_checks()
