from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def initialize_existing(apps, schema_editor):
    Hunt = apps.get_model('treasure_hunt', 'Hunt')
    Entry = apps.get_model('treasure_hunt', 'Participation')
    Stop = apps.get_model('treasure_hunt', 'Stop')
    alias = schema_editor.connection.alias
    for hunt in Hunt.objects.using(alias).all().iterator():
        fields = []
        if not hunt.first_clue:
            clue = Stop.objects.using(alias).filter(hunt_id=hunt.pk).order_by('position').values_list('clue', flat=True).first()
            if clue:
                hunt.first_clue = clue
                fields.append('first_clue')
        first_start = Entry.objects.using(alias).filter(hunt_id=hunt.pk).order_by('started_at').values_list('started_at', flat=True).first()
        if not hunt.starts_at and (hunt.active or first_start):
            hunt.starts_at = first_start or timezone.now()
            hunt.closes_at = hunt.starts_at + timedelta(days=60)
            fields.extend(['starts_at', 'closes_at'])
        if fields:
            hunt.save(using=alias, update_fields=fields)


class Migration(migrations.Migration):
    dependencies = [('treasure_hunt', '0006_hunt_closed_at_hunt_closes_at_hunt_deleted_at_and_more')]
    operations = [migrations.RunPython(initialize_existing, migrations.RunPython.noop)]
