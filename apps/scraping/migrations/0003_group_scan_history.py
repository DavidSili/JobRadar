from collections import defaultdict
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import migrations


def group_history(apps, schema_editor):
    batch_model = apps.get_model("scraping", "ScrapeBatch")
    run_model = apps.get_model("scraping", "ScanRun")
    db = schema_editor.connection.alias
    runs = run_model.objects.using(db).filter(batch__isnull=True)
    zone = ZoneInfo(settings.TIME_ZONE)
    days = defaultdict(list)
    for pk, started_at in (
        runs.order_by("started_at").values_list("pk", "started_at").iterator()
    ):
        days[started_at.astimezone(zone).date()].append((pk, started_at))

    for day, entries in days.items():
        batch = batch_model.objects.using(db).create(
            started_at=entries[0][1],
            historical_date=day,
            trigger="historical",
            status="historical",
        )
        for offset in range(0, len(entries), 500):
            runs.filter(pk__in=[pk for pk, _ in entries[offset : offset + 500]]).update(
                batch_id=batch.pk
            )


class Migration(migrations.Migration):
    dependencies = [("scraping", "0002_scrape_batch")]

    operations = [migrations.RunPython(group_history, migrations.RunPython.noop)]
