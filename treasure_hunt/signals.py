from django.db import transaction
from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver

from jobs.models import CompanyProfile
from .models import Visit, Hunt


@receiver(pre_delete, sender=CompanyProfile)
def pause_deleted_shop_routes(sender, instance, **kwargs):
    # Existing account deletion remains available; historical shop names survive.
    Hunt.objects.filter(stops__shop=instance, active=True).update(active=False)


@receiver(post_delete, sender=Visit)
def remove_selfie(sender, instance, **kwargs):
    if instance.selfie:
        storage, name = instance.selfie.storage, instance.selfie.name
        transaction.on_commit(lambda: storage.delete(name))
