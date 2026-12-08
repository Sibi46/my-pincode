from django.db.models import Sum, Value, IntegerField
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Participation, PointEvent


def award_points(visit, kind):
    """Called within the hunt/participant transaction, never with client amounts."""
    eligible = {
        'qr': bool(visit.scanned_at),
        'quiz': bool(visit.scanned_at and visit.quiz_passed_at),
        'selfie': bool(visit.scanned_at and visit.quiz_finished and visit.completed_at and (
            (visit.selfie and visit.selfie_status == 'approved' and visit.reviewed_at)
            or (visit.flick_id and visit.flick.moderation_status == 'approved' and visit.flick.reviewed_at))),
    }
    if not eligible.get(kind):
        raise ValueError('This point award has not been earned.')
    return PointEvent.objects.get_or_create(visit=visit, kind=kind, defaults={'amount': 10})


def deduct_wrong_answer(visit):
    if not visit.scanned_at or not visit.quiz_submitted_at or visit.quiz_passed_at:
        raise ValueError('This quiz has not earned a wrong-answer deduction.')
    return PointEvent.objects.get_or_create(visit=visit, kind='wrong', defaults={'amount': -5})


def finish_shop(entry, visit):
    if not visit.scanned_at or not visit.quiz_finished:
        raise ValueError('Complete the QR and quiz first.')
    if not visit.flick_id and visit.selfie_status not in {'pending', 'approved', 'rejected', 'skipped'}:
        raise ValueError('Choose to upload or skip the optional selfie.')
    if not visit.completed_at:
        visit.completed_at = timezone.now()
        visit.save(update_fields=['completed_at'])
    done = entry.visits.filter(completed_at__isnull=False).values('stop_id')
    if not entry.completed_at and not entry.hunt.stops.exclude(pk__in=done).exists():
        entry.completed_at = visit.completed_at
        entry.save(update_fields=['completed_at'])


def scoreboard(hunt):
    return Participation.objects.filter(hunt=hunt, user__is_active=True).annotate(
        earned=Coalesce(Sum('visits__point_events__amount'), Value(0), output_field=IntegerField())
    ).order_by('-earned', 'started_at', 'pk')


def points_summary(entry):
    earned = PointEvent.objects.filter(visit__participation=entry).aggregate(total=Sum('amount'))['total'] or 0
    from django.db.models import Q
    pending = entry.visits.filter(Q(selfie_status='pending') | Q(flick__moderation_status='pending')).count() * 10
    rank = None
    if earned:
        rank = next((n for n, row in enumerate(scoreboard(entry.hunt).values('pk'), 1) if row['pk'] == entry.pk), None)
    return {'earned_points': earned, 'pending_points': pending, 'player_rank': rank}
