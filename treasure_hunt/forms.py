import uuid
import warnings
from datetime import timedelta
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError
from django import forms
from django.core.files.base import ContentFile
from django.forms import formset_factory

from jobs.models import CompanyProfile
from jobportal.pincode_policy import validate_pincode
from .models import Hunt, Stop, Question


class PinLookupForm(forms.Form):
    def clean_pincode(self):
        value = self.cleaned_data['pincode']
        validate_pincode(value)
        return value

    pincode = forms.RegexField(regex=r'^[1-9][0-9]{5}$', max_length=6, min_length=6,
        label='Your PIN code', error_messages={'invalid': 'Enter a valid six-digit PIN code.'},
        widget=forms.TextInput(attrs={'inputmode': 'numeric', 'autocomplete': 'postal-code', 'placeholder': 'Enter your 6-digit PIN code'}))


class HuntForm(forms.ModelForm):
    first_clue = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={'rows': 3}),
        help_text='The opening clue must lead to the lowest-position shop. Participants see it after Start.')

    def save(self, commit=True):
        hunt = super().save(commit=False)
        if hunt.starts_at:
            hunt.closes_at = hunt.starts_at + timedelta(days=60)
        else:
            hunt.closes_at = None
        if commit:
            hunt.save()
        return hunt

    def clean_pincode(self):
        value = self.cleaned_data['pincode']
        validate_pincode(value)
        return value

    class Meta:
        model = Hunt
        fields = ['title', 'pincode', 'description', 'first_clue', 'starts_at']
        widgets = {'description': forms.Textarea(attrs={'rows': 3}),
                   'starts_at': forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'})}
        help_texts = {'starts_at': 'Optional scheduled start (India time). Otherwise Start begins now. Closes after 60 days; pausing does not reset this clock.'}


class StopForm(forms.ModelForm):
    class Meta:
        model = Stop
        fields = ['shop', 'position', 'clue']
        widgets = {'clue': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, hunt, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.hunt = hunt
        self.fields['shop'].required = True
        self.fields['position'].help_text = 'Use a unique positive number. Shops run in ascending order; gaps such as 1, 3, 5 are allowed.'
        self.fields['shop'].queryset = CompanyProfile.objects.filter(user__is_active=True, user__pincode=hunt.pincode).select_related('user').order_by('company_name')
        self.fields['shop'].help_text = 'Choose an existing active business in this hunt’s pincode.'

    def clean(self):
        data = super().clean()
        others = Stop.objects.filter(hunt=self.instance.hunt).exclude(pk=self.instance.pk)
        if data.get('position') and others.filter(position=data['position']).exists():
            self.add_error('position', 'This position is already occupied. Choose an unused shop position.')
        if data.get('shop'):
            existing = others.filter(shop=data['shop']).first()
            if existing:
                self.add_error('shop', f'This business is already added at position {existing.position}. Choose a different business.')
        return data


class QuestionForm(forms.Form):
    text = forms.CharField(max_length=500, label='Question')
    option_a = forms.CharField(max_length=200, label='Option A')
    option_b = forms.CharField(max_length=200, label='Option B')
    option_c = forms.CharField(max_length=200, label='Option C')
    option_d = forms.CharField(max_length=200, label='Option D')
    correct_option = forms.ChoiceField(choices=[('', 'Choose the correct answer')] + list(Question.OPTIONS), label='Correct answer')

    def clean(self):
        data = super().clean()
        options = [data.get('option_' + key, '').strip().casefold() for key in 'abcd']
        if all(options) and len(set(options)) != 4:
            raise forms.ValidationError('Use four different answer options.')
        return data


QuestionSet = formset_factory(QuestionForm, extra=4, min_num=1, max_num=5, validate_min=True, validate_max=True, absolute_max=5)


class AnswersForm(forms.Form):
    def __init__(self, *args, questions, **kwargs):
        super().__init__(*args, **kwargs)
        for question in questions:
            self.fields[f'q_{question.pk}'] = forms.ChoiceField(
                label=f'{question.position}. {question.text}',
                choices=[(letter, getattr(question, 'option_' + letter.lower())) for letter in 'ABCD'],
                widget=forms.RadioSelect,
            )


class SelfieForm(forms.Form):
    selfie = forms.FileField(label='Your selfie with the shop', widget=forms.ClearableFileInput(attrs={
        'accept': 'image/jpeg,image/png,image/webp', 'capture': 'user',
    }))
    consent = forms.BooleanField(label='I agree to share this shop selfie privately with the Treasure Hunt Super Admin.')

    def clean_selfie(self):
        upload = self.cleaned_data['selfie']
        if upload.size > 8 * 1024 * 1024:
            raise forms.ValidationError('Choose an image no larger than 8 MB.')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(upload) as image:
                    if image.format not in {'JPEG', 'PNG', 'WEBP'} or image.width * image.height > 20_000_000:
                        raise forms.ValidationError('Use a JPEG, PNG or WebP image up to 20 megapixels.')
                    image.load()
                    image = ImageOps.exif_transpose(image).convert('RGB')
                    image.thumbnail((2000, 2000))
                    content = BytesIO()
                    image.save(content, 'JPEG', quality=85)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError):
            raise forms.ValidationError('Choose a valid JPEG, PNG or WebP photo.')
        return ContentFile(content.getvalue(), name=uuid.uuid4().hex + '.jpg')
