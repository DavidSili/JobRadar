from django.db import migrations


def migrate_ivana(apps, schema_editor):
    Job = apps.get_model("jobs", "Job")
    Person = apps.get_model("sources", "Person")
    MatchingRules = apps.get_model("sources", "MatchingRules")
    db = schema_editor.connection.alias
    pattern = (
        MatchingRules.objects.using(db)
        .filter(pk=1)
        .values_list("ivana", flat=True)
        .first()
    )
    jobs = Job.objects.using(db).filter(relevant_ivana=True)
    if pattern or jobs.exists():
        person = Person.objects.using(db).create(
            name="Ivana", slug="ivana", pattern=pattern or ""
        )
        person.relevant_jobs.add(*jobs.values_list("pk", flat=True))


def restore_ivana(apps, schema_editor):
    Person = apps.get_model("sources", "Person")
    Job = apps.get_model("jobs", "Job")
    MatchingRules = apps.get_model("sources", "MatchingRules")
    db = schema_editor.connection.alias
    person = Person.objects.using(db).filter(slug="ivana").first()
    if person:
        MatchingRules.objects.using(db).update_or_create(
            pk=1, defaults={"ivana": person.pattern}
        )
        Job.objects.using(db).filter(relevant_people=person).update(relevant_ivana=True)


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0004_configurable_people"),
        ("sources", "0002_configurable_people"),
    ]

    operations = [
        migrations.RunPython(migrate_ivana, restore_ivana),
    ]
