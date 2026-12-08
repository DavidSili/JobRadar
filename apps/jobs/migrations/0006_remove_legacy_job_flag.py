from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("jobs", "0005_migrate_ivana")]

    operations = [
        migrations.RemoveField(model_name="job", name="relevant_ivana"),
    ]
