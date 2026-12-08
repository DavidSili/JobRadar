from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("sources", "0002_configurable_people"),
        ("jobs", "0006_remove_legacy_job_flag"),
    ]

    operations = [
        migrations.RemoveField(model_name="matchingrules", name="ivana"),
        migrations.AlterModelOptions(
            name="person",
            options={
                "ordering": ("name", "pk"),
                "verbose_name_plural": "Osobe za relevantnost",
            },
        ),
    ]
