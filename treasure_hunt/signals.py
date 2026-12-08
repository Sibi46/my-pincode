from django.db import transaction
from django.db.models.signals import post_delete, pre_delete, post_save
from django.dispatch import receiver

from jobs.models import CompanyProfile, Flick
from .models import Visit, Hunt


@receiver(post_save, sender=Flick)
def approved_hunt_flick_points(sender, instance, **kwargs):
    if instance.moderation_status != 'approved' or not instance.reviewed_at:
        return
    from .models import Participation
    from .services import award_points
    for target in Visit.objects.filter(flick_id=instance.pk, completed_at__isnull=False):
        with transaction.atomic():
            Hunt.objects.select_for_update().get(pk=target.participation.hunt_id)
            Participation.objects.select_for_update().get(pk=target.participation_id)
            visit = Visit.objects.select_for_update().get(pk=target.pk)
            if visit.scanned_at and visit.quiz_passed_at:
                award_points(visit, 'selfie')


@receiver(pre_delete, sender=CompanyProfile)
def pause_deleted_shop_routes(sender, instance, **kwargs):
    # Existing account deletion remains available; historical shop names survive.
    Hunt.objects.filter(stops__shop=instance, active=True).update(active=False)


@receiver(post_delete, sender=Visit)
def remove_selfie(sender, instance, **kwargs):
    if instance.selfie:
        storage, name = instance.selfie.storage, instance.selfie.name
        transaction.on_commit(lambda: storage.delete(name))
