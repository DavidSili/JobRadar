import re

from django.db import migrations


def clear_excluded_recommendations(apps, schema_editor):
    job = apps.get_model("jobs", "Job")
    jobs = job.objects.using(schema_editor.connection.alias).filter(relevant=True)
    pattern = re.compile(r"\b(?:intern|internship)s?\b", re.I)
    excluded_ids = [
        pk
        for pk, title in jobs.values_list("pk", "title").iterator()
        if pattern.search(title)
    ]
    jobs.filter(pk__in=excluded_ids).update(relevant=False)


class Migration(migrations.Migration):
    dependencies = [("sources", "0004_personal_exclusions")]

    operations = [
        migrations.RunPython(clear_excluded_recommendations, migrations.RunPython.noop),
    ]
