"""The launch service area, enforced on every submitted postal-code field."""
import json
import re

from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

ALLOWED_PINCODE = '600073'
PINCODE_MESSAGE = 'OurPincode is currently available only in pincode 600073 (Selaiyur).'


def pincode_field(name):
    name = re.sub(r'[^a-z0-9]', '', str(name).lower())
    return ('pincode' in name or 'postalcode' in name or 'zipcode' in name
            or name in {'pin', 'pins', 'servicepins', 'targetpins'})


def validate_pincode(value):
    """Optional fields may stay empty; lists may contain only the launch PIN."""
    if value is None or value == '':
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            validate_pincode(item)
        return
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise ValidationError(PINCODE_MESSAGE)
    tokens = re.split(r'[,;\s]+', str(value).strip())
    if any(token and token != ALLOWED_PINCODE for token in tokens):
        raise ValidationError(PINCODE_MESSAGE)


def validate_payload(payload, *, resolve_ids=False):
    if isinstance(payload, dict):
        for key in payload:
            values = payload.getlist(key) if hasattr(payload, 'getlist') else payload[key]
            if pincode_field(key):
                if resolve_ids and key in {'pincode', 'pincode_id'}:
                    from jobs.models import PinCode
                    for value in values if isinstance(values, list) else [values]:
                        if value not in (None, ''):
                            if not str(value).isascii() or not str(value).isdigit():
                                raise ValidationError(PINCODE_MESSAGE)
                            if not PinCode.objects.filter(pk=value, code=ALLOWED_PINCODE).exists():
                                raise ValidationError(PINCODE_MESSAGE)
                else:
                    validate_pincode(values)
            elif isinstance(values, (dict, list)):
                validate_payload(values)
    elif isinstance(payload, list):
        for item in payload:
            validate_payload(item)


class PincodePolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Static/media requests do not carry application postal-code inputs.
        if request.path.startswith(('/static/', '/media/')):
            return self.get_response(request)
        try:
            validate_payload(request.GET)
            if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
                if request.content_type == 'application/json':
                    try:
                        payload = json.loads(request.body or b'{}')
                        validate_payload(payload, resolve_ids=request.path.startswith('/news/desk/agents/'))
                    except (ValueError, UnicodeDecodeError):
                        return JsonResponse({'success': False, 'error': 'Invalid JSON.'}, status=400)
                else:
                    payload = request.POST
                    validate_payload(request.POST, resolve_ids=request.path.startswith('/news/desk/agents/'))
                if request.path in {'/register/process/', '/api/quick-register/'}:
                    main_pin = (payload.get('pincode') or payload.get('emp_pincode') or '') if isinstance(payload, dict) else ''
                    if str(main_pin).strip() != ALLOWED_PINCODE:
                        raise ValidationError(PINCODE_MESSAGE)
                if request.path.startswith('/super-admin/pincodes/'):
                    validate_pincode(request.POST.get('code'))
                if (request.path in {'/offers/post/', '/advertise/register/', '/businesses/add/'}
                        and request.user.is_authenticated and request.user.pincode != ALLOWED_PINCODE):
                    raise ValidationError(PINCODE_MESSAGE)
                # An OTP submitted after rollout must not revive old registration data.
                if request.path == '/api/verify-register-otp/':
                    validate_payload(request.session.get('reg_data', {}))
            lookup = re.fullmatch(r'/api/pincode/([^/]+)/?', request.path)
            if lookup:
                validate_pincode(lookup[1])
        except ValidationError:
            if (request.path.startswith('/api/') or request.content_type == 'application/json'
                    or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                    or 'application/json' in request.headers.get('Accept', '')
                    or request.GET.get('format') == 'json'):
                return JsonResponse({'success': False, 'error': PINCODE_MESSAGE,
                                     'allowed_pincode': ALLOWED_PINCODE}, status=400)
            return HttpResponse(render_to_string('pincode_unavailable.html'), status=400)
        # Ignore stale discovery preferences without rewriting the user's profile.
        for key in ('active_pincode', 'offers_pincode', 'news_pincode'):
            if request.session.get(key) != ALLOWED_PINCODE:
                request.session[key] = ALLOWED_PINCODE
        return self.get_response(request)
