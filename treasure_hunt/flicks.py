"""Link a moderated public Flick to an already-earned shop quiz step."""
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.urls import reverse

from .models import Hunt, Participation, Visit


def upload_url(visit):
    return reverse('post_flick') + '?' + urlencode({'hunt_visit': str(visit.pk)})


def upload_visit(request, *, lock=False):
    value = request.POST.get('hunt_visit') or request.GET.get('hunt_visit')
    if not value:
        return None
    try:
        visit_id = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise PermissionDenied('Invalid Treasure Hunt step.')
    visit = get_object_or_404(Visit.objects.select_related('participation__hunt'),
                              pk=visit_id, participation__user=request.user)
    if lock:
        Hunt.objects.select_for_update().get(pk=visit.participation.hunt_id)
        Participation.objects.select_for_update().get(pk=visit.participation_id)
        visit = Visit.objects.select_for_update().get(pk=visit_id)
    if not visit.participation.hunt.is_open or not visit.scanned_at or not visit.quiz_finished:
        raise PermissionDenied('Scan this shop QR and submit all shop answers before uploading its Flick.')
    if visit.completed_at:
        if visit.flick_id:
            return visit  # Retry returns existing progress, never another Flick or points.
        if visit.selfie_status in {'skipped', 'rejected'}:
            return visit  # Optional late post does not replay QR or quiz steps.
        raise PermissionDenied('This shop step is already completed.')
    from .views import current_stop
    stop = current_stop(visit.participation)
    if not stop or stop.pk != visit.stop_id:
        raise PermissionDenied('Complete your current shop first.')
    return visit


def link_submission(visit, flick):
    from .services import finish_shop
    was_completed = bool(visit.completed_at)
    visit.flick = flick
    visit.save(update_fields=['flick'])
    finish_shop(visit.participation, visit)
    return not was_completed
