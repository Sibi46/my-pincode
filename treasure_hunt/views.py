import io
from functools import wraps
from urllib.parse import urlsplit
from uuid import UUID

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .forms import HuntForm, StopForm, QuestionSet, AnswersForm, SelfieForm
from .models import Hunt, Stop, Question, Participation, Visit


def is_manager(user):
    return user.is_authenticated and user.is_active and (user.is_superuser or user.admin_role == 'super_admin')


def manager_only(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not is_manager(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped


def current_stop(entry):
    done = entry.visits.filter(completed_at__isnull=False).values('stop_id')
    return entry.hunt.stops.exclude(pk__in=done).select_related('shop', 'shop__user').order_by('position').first()


def allowed_hunt(hunt):
    if not hunt.active:
        raise PermissionDenied('This hunt is currently paused or has not been published.')


def editable(hunt):
    return not hunt.active and not hunt.participations.exists()


@require_safe
def index(request):
    hunts = Hunt.objects.filter(active=True).annotate(shop_count=Count('stops'))
    area = getattr(request, 'active_area', None) or request.GET.get('pincode', '')
    if area:
        hunts = hunts.filter(pincode=area)
    entries = Participation.objects.filter(user=request.user).select_related('hunt') if request.user.is_authenticated else []
    return render(request, 'treasure_hunt/index.html', {'hunts': hunts, 'entries': entries, 'manager': is_manager(request.user)})


@require_safe
def detail(request, pk):
    hunt = get_object_or_404(Hunt, pk=pk, active=True)
    entry = Participation.objects.filter(hunt=hunt, user=request.user).first() if request.user.is_authenticated else None
    return render(request, 'treasure_hunt/detail.html', {'hunt': hunt, 'entry': entry, 'shop_count': hunt.stops.count()})


@login_required
@require_POST
def start(request, pk):
    with transaction.atomic():
        hunt = get_object_or_404(Hunt.objects.select_for_update(), pk=pk)
        allowed_hunt(hunt)
        if hunt.configuration_errors():
            return HttpResponseBadRequest('This hunt is not ready. Please contact the organiser.')
        Participation.objects.get_or_create(hunt=hunt, user=request.user)
    return redirect('treasure_hunt:progress', pk=pk)


@login_required
@require_safe
def progress(request, pk):
    entry = get_object_or_404(Participation.objects.select_related('hunt'), hunt_id=pk, user=request.user)
    stop = current_stop(entry)
    visit = entry.visits.filter(stop=stop).first() if stop else None
    completed = entry.visits.filter(completed_at__isnull=False).select_related('stop__shop').order_by('stop__position')
    return render(request, 'treasure_hunt/progress.html', {
        'entry': entry, 'hunt': entry.hunt, 'stop': stop, 'visit': visit,
        'completed': completed, 'done': completed.count(), 'total': entry.hunt.stops.count(),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def scan(request, pk):
    entry = get_object_or_404(Participation.objects.select_related('hunt'), user=request.user, hunt_id=pk)
    allowed_hunt(entry.hunt)
    if not current_stop(entry):
        return redirect('treasure_hunt:progress', pk=pk)
    error = ''
    if request.method == 'POST':
        value = request.POST.get('qr_value', '').strip()
        try:
            parsed = urlsplit(value)
            if parsed.netloc:
                if parsed.scheme not in {'http', 'https'} or parsed.netloc != request.get_host():
                    raise ValueError
                prefix = '/treasure-hunt/check-in/'
                if not parsed.path.startswith(prefix) or parsed.query or parsed.fragment:
                    raise ValueError
                token = UUID(parsed.path[len(prefix):].strip('/'))
            else:
                token = UUID(value)
            stop = Stop.objects.get(qr_token=token, hunt=entry.hunt)
            if stop.pk != current_stop(entry).pk:
                raise ValueError
            return redirect('treasure_hunt:check_in', token=token)
        except (ValueError, Stop.DoesNotExist):
            error = 'This is not the QR code for your current shop. Follow your current clue and try again.'
    return render(request, 'treasure_hunt/scan.html', {'hunt': entry.hunt, 'error': error}, status=400 if error else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def check_in(request, token):
    stop = get_object_or_404(Stop.objects.select_related('hunt', 'shop'), qr_token=token)
    with transaction.atomic():
        hunt = Hunt.objects.select_for_update().get(pk=stop.hunt_id)
        allowed_hunt(hunt)
        entry = Participation.objects.select_for_update().filter(hunt=hunt, user=request.user).first()
        next_stop = current_stop(entry) if entry else hunt.stops.order_by('position').first()
        if not next_stop or next_stop.pk != stop.pk:
            raise PermissionDenied('Complete your current shop before scanning another shop.')
        if request.method == 'POST':
            if hunt.configuration_errors():
                return HttpResponseBadRequest('This hunt is not ready. Please contact the organiser.')
            if not entry:
                entry = Participation.objects.create(hunt=hunt, user=request.user)
            visit, _ = Visit.objects.get_or_create(participation=entry, stop=stop)
            if not visit.scanned_at:
                visit.scanned_at = timezone.now()
                visit.save(update_fields=['scanned_at'])
            return redirect('treasure_hunt:questions', pk=hunt.pk)
    return render(request, 'treasure_hunt/check_in.html', {'stop': stop})


@login_required
@require_http_methods(['GET', 'POST'])
def questions(request, pk):
    with transaction.atomic():
        hunt = get_object_or_404(Hunt.objects.select_for_update(), pk=pk)
        allowed_hunt(hunt)
        entry = get_object_or_404(Participation.objects.select_for_update(), hunt=hunt, user=request.user)
        stop = current_stop(entry)
        if not stop:
            return redirect('treasure_hunt:progress', pk=pk)
        visit = get_object_or_404(Visit, participation=entry, stop=stop, scanned_at__isnull=False)
        if visit.quiz_passed_at:
            return redirect('treasure_hunt:selfie', pk=pk)
        items = list(stop.questions.order_by('position'))
        if len(items) != 5:
            return HttpResponseBadRequest('This shop needs five configured questions. Contact the organiser.')
        form = AnswersForm(request.POST or None, questions=items)
        if request.method == 'POST' and form.is_valid():
            now = timezone.now()
            if visit.last_answer_at and (now - visit.last_answer_at).total_seconds() < 2:
                form.add_error(None, 'Please wait a moment before trying again.')
            else:
                visit.answer_attempts += 1
                visit.last_answer_at = now
                correct = sum(form.cleaned_data[f'q_{q.pk}'] == q.correct_option for q in items)
                if correct == 5:
                    visit.quiz_passed_at = now
                visit.save(update_fields=['answer_attempts', 'last_answer_at', 'quiz_passed_at'])
                if correct == 5:
                    return redirect('treasure_hunt:selfie', pk=pk)
                form.add_error(None, f'{correct} of 5 answers are correct. All five must be correct to continue. Try again.')
    return render(request, 'treasure_hunt/questions.html', {'hunt': hunt, 'stop': stop, 'form': form})


@login_required
@require_http_methods(['GET', 'POST'])
def selfie(request, pk):
    form = SelfieForm(request.POST or None, request.FILES or None)
    # Validate images before holding database locks.
    valid = request.method == 'POST' and form.is_valid()
    stored = None
    try:
        with transaction.atomic():
            hunt = get_object_or_404(Hunt.objects.select_for_update(), pk=pk)
            allowed_hunt(hunt)
            entry = get_object_or_404(Participation.objects.select_for_update(), hunt=hunt, user=request.user)
            stop = current_stop(entry)
            if not stop:
                return redirect('treasure_hunt:progress', pk=pk)
            visit = get_object_or_404(Visit, participation=entry, stop=stop, scanned_at__isnull=False, quiz_passed_at__isnull=False)
            if valid:
                photo = form.cleaned_data['selfie']
                visit.selfie.save(photo.name, photo, save=False)
                stored = (visit.selfie.storage, visit.selfie.name)
                visit.completed_at = timezone.now()
                visit.save(update_fields=['selfie', 'completed_at'])
                if current_stop(entry) is None:
                    entry.completed_at = visit.completed_at
                    entry.save(update_fields=['completed_at'])
                messages.success(request, 'Shop completed! Your next clue is ready.' if not entry.completed_at else 'Treasure Hunt completed! Well done.')
                return redirect('treasure_hunt:progress', pk=pk)
    except Exception:
        if stored:
            stored[0].delete(stored[1])
        raise
    return render(request, 'treasure_hunt/selfie.html', {'hunt': hunt, 'stop': stop, 'form': form})


@login_required
@require_safe
def selfie_image(request, visit_id):
    visit = get_object_or_404(Visit.objects.select_related('participation'), pk=visit_id)
    if visit.participation.user_id != request.user.pk and not is_manager(request.user):
        raise PermissionDenied
    if not visit.selfie:
        return HttpResponse(status=404)
    try:
        response = FileResponse(visit.selfie.open('rb'), content_type='image/jpeg')
    except FileNotFoundError:
        return HttpResponse(status=404)
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@manager_only
@require_http_methods(['GET', 'POST'])
def manage(request):
    form = HuntForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        hunt = form.save()
        return redirect('treasure_hunt:manage_hunt', pk=hunt.pk)
    return render(request, 'treasure_hunt/manage.html', {'hunts': Hunt.objects.annotate(player_count=Count('participations', distinct=True)), 'form': form})


@manager_only
@require_http_methods(['GET', 'POST'])
def manage_hunt(request, pk):
    hunt = get_object_or_404(Hunt, pk=pk)
    form = HuntForm(instance=hunt)
    if request.method == 'POST':
        with transaction.atomic():
            hunt = Hunt.objects.select_for_update().get(pk=pk)
            action = request.POST.get('action')
            if action == 'publish':
                errors = hunt.configuration_errors()
                if errors:
                    for error in errors:
                        messages.error(request, error)
                else:
                    hunt.active = True
                    hunt.save(update_fields=['active'])
                    messages.success(request, 'Treasure Hunt published.')
            elif action == 'pause':
                hunt.active = False
                hunt.save(update_fields=['active'])
                messages.success(request, 'Treasure Hunt paused. Participant progress is retained.')
            elif action == 'save':
                if not editable(hunt):
                    raise PermissionDenied('Hunt content is locked once participants start. Create a new hunt for a different route.')
                form = HuntForm(request.POST, instance=hunt)
                if form.is_valid():
                    form.save()
                else:
                    return render(request, 'treasure_hunt/manage_hunt.html', {'hunt': hunt, 'form': form, 'editable': True, 'stops': hunt.stops.select_related('shop')})
            else:
                return HttpResponseBadRequest('Unknown action.')
        return redirect('treasure_hunt:manage_hunt', pk=pk)
    entries = hunt.participations.select_related('user').annotate(done=Count('visits', filter=Q(visits__completed_at__isnull=False))).order_by('-started_at')[:100]
    return render(request, 'treasure_hunt/manage_hunt.html', {'hunt': hunt, 'form': form, 'editable': editable(hunt), 'stops': hunt.stops.select_related('shop').prefetch_related('questions'), 'entries': entries})


@manager_only
@require_http_methods(['GET', 'POST'])
def manage_stop(request, pk, stop_id=None):
    hunt = get_object_or_404(Hunt, pk=pk)
    if not editable(hunt):
        raise PermissionDenied('Pause the hunt before editing. Routes with participants are locked; create a new hunt to make changes.')
    stop = get_object_or_404(Stop, pk=stop_id, hunt=hunt) if stop_id else Stop(hunt=hunt, position=hunt.stops.count() + 1)
    initial = list(stop.questions.order_by('position').values('text', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option')) if stop.pk else []
    form = StopForm(request.POST or None, instance=stop, hunt=hunt)
    questions_form = QuestionSet(request.POST or None, initial=initial, prefix='questions')
    if request.method == 'POST' and form.is_valid() and questions_form.is_valid():
        try:
            with transaction.atomic():
                locked = Hunt.objects.select_for_update().get(pk=pk)
                if not editable(locked):
                    raise PermissionDenied('This hunt is no longer editable.')
                # Recheck uniqueness under the same lock used by publish/start.
                form.instance.full_clean()
                stop = form.save()
                for position, data in enumerate(questions_form.cleaned_data, 1):
                    Question.objects.update_or_create(stop=stop, position=position, defaults=data)
            return redirect('treasure_hunt:manage_hunt', pk=pk)
        except ValidationError:
            form.add_error(None, 'This shop or route position is already used, or the shop details changed. Refresh and choose another position.')
    return render(request, 'treasure_hunt/manage_stop.html', {'hunt': hunt, 'form': form, 'question_forms': questions_form, 'stop': stop})


@manager_only
@require_safe
def print_qr(request, stop_id):
    stop = get_object_or_404(Stop.objects.select_related('shop', 'hunt'), pk=stop_id)
    url = request.build_absolute_uri(reverse('treasure_hunt:check_in', args=[stop.qr_token]))
    return render(request, 'treasure_hunt/print_qr.html', {'stop': stop, 'qr_url': url})


@manager_only
@require_safe
def qr_image(request, stop_id):
    stop = get_object_or_404(Stop, pk=stop_id)
    url = request.build_absolute_uri(reverse('treasure_hunt:check_in', args=[stop.qr_token]))
    content = io.BytesIO()
    qrcode.make(url).save(content, format='PNG')
    response = HttpResponse(content.getvalue(), content_type='image/png')
    response['Cache-Control'] = 'private, no-store'
    return response


@manager_only
@require_safe
def participant(request, entry_id):
    entry = get_object_or_404(Participation.objects.select_related('user', 'hunt'), pk=entry_id)
    visits = entry.visits.select_related('stop__shop').order_by('stop__position')
    return render(request, 'treasure_hunt/participant.html', {'entry': entry, 'visits': visits})
