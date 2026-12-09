import uuid
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from .storage import SelfieStorage


class Hunt(models.Model):
    title = models.CharField(max_length=150)
    pincode = models.CharField(max_length=6, validators=[RegexValidator(r'^[1-9][0-9]{5}$', 'Enter a valid six-digit pincode.')])
    description = models.TextField(max_length=1500, blank=True)
    first_clue = models.TextField(max_length=2000, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True, db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        changed = set()
        if self.active and not self.starts_at and not self.closed_at and not self.deleted_at:
            self.starts_at = timezone.now()
            changed.add('starts_at')
        if self.starts_at and not self.closes_at:
            self.closes_at = self.starts_at + timedelta(days=60)
            changed.add('closes_at')
        if kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields']) | changed
        super().save(*args, **kwargs)

    @property
    def is_closed(self):
        return bool(self.closed_at or (self.closes_at and timezone.now() >= self.closes_at))

    @property
    def is_open(self):
        return bool(self.active and not self.deleted_at and not self.is_closed
                    and (not self.starts_at or self.starts_at <= timezone.now()))

    @property
    def status_label(self):
        if self.deleted_at:
            return 'Deleted (history)'
        if self.is_closed:
            return 'Closed'
        if self.active and self.starts_at and self.starts_at > timezone.now():
            return 'Scheduled'
        return 'Running' if self.is_open else 'Draft / paused'

    def configuration_errors(self):
        stops = list(self.stops.prefetch_related('questions').order_by('position'))
        if not stops:
            return ['Add at least one shop before publishing.']
        errors = []
        positions = [s.position for s in stops]
        if any(position < 1 for position in positions) or len(positions) != len(set(positions)):
            errors.append('Each shop needs a different positive position. Shops are visited in ascending position order.')
        for stop in stops:
            questions = list(stop.questions.all())
            if not 1 <= len(questions) <= 5 or sorted(q.position for q in questions) != list(range(1, len(questions) + 1)):
                errors.append(f'Shop {stop.position} needs one to five questions in order.')
            if not stop.shop:
                errors.append(f'Shop {stop.position} is no longer available. Create a new route or replace it before publishing.')
                continue
            if not stop.shop.user.is_active:
                errors.append(f'Shop {stop.position} has an inactive business account.')
            if stop.shop.user.pincode != self.pincode:
                errors.append(f'Shop {stop.position} is outside this hunt’s pincode.')
        return errors


class Stop(models.Model):
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE, related_name='stops')
    shop = models.ForeignKey('jobs.CompanyProfile', on_delete=models.SET_NULL, null=True, related_name='treasure_stops')
    shop_name = models.CharField(max_length=200, blank=True)
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    clue = models.TextField(max_length=2000)
    qr_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['hunt', 'position'], name='hunt_unique_stop_position'),
            models.UniqueConstraint(fields=['hunt', 'shop'], name='hunt_unique_shop'),
        ]

    def __str__(self):
        return f'{self.hunt}: shop {self.position}'

    @property
    def display_shop_name(self):
        return self.shop.company_name if self.shop else self.shop_name

    def save(self, *args, **kwargs):
        if self.shop_id:
            self.shop_name = self.shop.company_name
        super().save(*args, **kwargs)


class Question(models.Model):
    OPTIONS = [('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')]
    stop = models.ForeignKey(Stop, on_delete=models.CASCADE, related_name='questions')
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    text = models.CharField(max_length=500)
    option_a = models.CharField(max_length=200)
    option_b = models.CharField(max_length=200)
    option_c = models.CharField(max_length=200)
    option_d = models.CharField(max_length=200)
    correct_option = models.CharField(max_length=1, choices=OPTIONS)

    class Meta:
        ordering = ['position']
        constraints = [models.UniqueConstraint(fields=['stop', 'position'], name='hunt_unique_question_position')]


class Participation(models.Model):
    hunt = models.ForeignKey(Hunt, on_delete=models.PROTECT, related_name='participations')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='treasure_hunts')
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    selected_stop = models.ForeignKey(Stop, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['hunt', 'user'], name='hunt_unique_participation')]


class Visit(models.Model):
    SELFIE_STATES = [('none', 'Not added'), ('pending', 'Awaiting approval'), ('approved', 'Approved'), ('rejected', 'Needs a new photo'), ('skipped', 'Skipped')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    participation = models.ForeignKey(Participation, on_delete=models.CASCADE, related_name='visits')
    stop = models.ForeignKey(Stop, on_delete=models.PROTECT, related_name='visits')
    scanned_at = models.DateTimeField(null=True, blank=True)
    quiz_passed_at = models.DateTimeField(null=True, blank=True)
    quiz_submitted_at = models.DateTimeField(null=True, blank=True)
    assigned_question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.SET_NULL, related_name='assigned_visits')
    last_answer_at = models.DateTimeField(null=True, blank=True)
    answer_attempts = models.PositiveIntegerField(default=0)
    selfie = models.FileField(storage=SelfieStorage(), upload_to='selfies/', blank=True)
    flick = models.ForeignKey('jobs.Flick', null=True, blank=True, on_delete=models.SET_NULL, related_name='treasure_visits')
    selfie_status = models.CharField(max_length=10, choices=SELFIE_STATES, default='none')
    skipped_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_treasure_selfies')
    review_note = models.CharField(max_length=500, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['participation', 'stop'], name='hunt_unique_visit')]

    @property
    def quiz_finished(self):
        return bool(self.quiz_submitted_at or self.quiz_passed_at)


class PointEvent(models.Model):
    KINDS = [('qr', 'Shop QR scan'), ('quiz', 'All shop answers correct'), ('selfie', 'Approved shop photo or Flick'), ('wrong', 'Wrong quiz answer deduction')]
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name='point_events')
    kind = models.CharField(max_length=10, choices=KINDS)
    amount = models.SmallIntegerField(default=10, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['visit', 'kind'], name='hunt_unique_point_event'),
            models.CheckConstraint(condition=(models.Q(kind='wrong', amount=-5) | models.Q(kind__in=['qr', 'quiz', 'selfie'], amount=10)), name='hunt_point_amount_policy'),
        ]


class ShopSubmission(models.Model):
    STATUS = [('pending', 'Pending review'), ('approved', 'Approved'), ('rejected', 'Rejected')]
    hunt = models.ForeignKey(Hunt, on_delete=models.CASCADE, related_name='shop_submissions')
    shop = models.ForeignKey('jobs.CompanyProfile', null=True, on_delete=models.SET_NULL)
    shop_name = models.CharField(max_length=200)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='hunt_submissions')
    clue = models.TextField(max_length=2000)
    questions = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=STATUS, default='pending')
    review_note = models.CharField(max_length=2000, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_stop = models.ForeignKey(Stop, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.UniqueConstraint(fields=['hunt', 'shop'], name='hunt_unique_shop_submission')]
