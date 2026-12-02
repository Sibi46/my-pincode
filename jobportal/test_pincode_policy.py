import json
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from jobportal.pincode_policy import PincodePolicyMiddleware, validate_payload, validate_pincode
from jobportal.seo import public_jobs, public_businesses
from jobs.account import selected_area
from jobs.models import User, CompanyProfile, Job, LocalOffer, State, District, PinCode


class PincodePolicyTests(TestCase):
    def request(self, path='/', data=None, method='get', **kwargs):
        request = getattr(RequestFactory(), method)(path, data or {}, **kwargs)
        request.session = {}
        request.user = AnonymousUser()
        return request

    def test_repeated_nested_and_list_values_cannot_bypass_policy(self):
        for payload in [
            {'pincode': '600100'}, {'emp_pincode': '600100'},
            {'location_pincode': '600100'}, {'preferred_pincode_2': '600100'},
            {'service_pins': '600073,600100'}, {'target_pincodes': ['600073', '600100']},
            {'address': {'postal_code': '600100'}}, {'pincode': True},
            {'pincode': '６０００７３'}, {'pincode': '600073oops'},
        ]:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                validate_payload(payload)
        validate_payload({'pincode': '600073', 'service_pins': ['600073'], 'preferred_pincode_1': ''})
        validate_payload({'otp': '123456', 'password': '600100', 'phone': '9876543210'})

    def test_all_location_writes_blocked_before_view_or_database_change(self):
        paths = ['/register/process/', '/employer/profile/update/', '/post-job/',
                 '/offers/post/', '/campus/institution/register/', '/tuition/register/',
                 '/vouchers/register/', '/coupons/admin/shops/create/']
        view = Mock(return_value=HttpResponse('should not run'))
        middleware = PincodePolicyMiddleware(view)
        before = User.objects.count()
        for path in paths:
            with self.subTest(path=path):
                response = middleware(self.request(path, {'pincode': '600100'}, 'post'))
                self.assertEqual(response.status_code, 400)
        view.assert_not_called()
        self.assertEqual(User.objects.count(), before)

    def test_json_errors_are_structured_and_no_otp_is_sent(self):
        with patch('django.core.mail.send_mail') as send:
            response = self.client.post('/api/send-register-otp/',
                json.dumps({'name': 'Test', 'phone': '9999999999', 'pincode': '600100'}),
                content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['allowed_pincode'], '600073')
        send.assert_not_called()

    def test_query_duplicates_and_lookup_path_are_rejected(self):
        for path in ['/jobs/?pincode=600100', '/businesses/?pincode=600100',
                     '/advertise/?pincode=600100', '/?pincode=600100&pincode=600073',
                     '/api/pincode/600100/', '/api/nearby-jobs/?pincode=600100&radius=500']:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 400)

    def test_allowed_pincode_reaches_view_and_stale_sessions_are_repaired(self):
        request = self.request('/jobs/', {'pincode': '600073'})
        request.session['active_pincode'] = '600100'
        view = Mock(return_value=HttpResponse('allowed'))
        self.assertEqual(PincodePolicyMiddleware(view)(request).status_code, 200)
        view.assert_called_once()
        self.assertEqual(request.session['active_pincode'], '600073')
        self.assertEqual(selected_area(request), '600073')
        request.GET = request.GET.copy()
        request.GET['pincode'] = ''
        self.assertEqual(selected_area(request), '600073')

    def test_cached_registration_cannot_create_outside_account(self):
        session = self.client.session
        session['reg_data'] = {'pincode': '600100'}
        session.save()
        response = self.client.post('/api/verify-register-otp/', {'otp': '123456'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['allowed_pincode'], '600073')

    def test_allowed_post_and_unrelated_numbers_are_not_blocked(self):
        request = self.request('/quiz/pincodeday/1/daily/', {'answer_id': '600100', 'choice': 'A'}, 'post')
        response = PincodePolicyMiddleware(lambda r: HttpResponse('allowed'))(request)
        self.assertEqual(response.status_code, 200)
        validate_pincode('600073')

    def test_allowed_registration_creates_business_with_launch_pincode(self):
        response = self.client.post('/register/process/', {
            'user_type': 'shop', 'phone': '9000000063', 'password': 'test-password',
            'org_name': 'Launch shop', 'owner_name': 'Test Owner', 'pincode': '600073',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertTrue(response.json()['success'], response.content)
        self.assertEqual(User.objects.get(phone='9000000063').pincode, '600073')

    def test_registration_cannot_omit_launch_pincode(self):
        response = self.client.post('/register/process/', {'user_type': 'individual'},
                                    HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['allowed_pincode'], '600073')

    def test_lookup_rejects_before_external_provider_even_without_middleware(self):
        from jobs.postal_areas import pincode_lookup
        with patch('jobs.postal_areas.urllib.request.urlopen') as provider:
            response = pincode_lookup(self.request(), '600100')
        self.assertEqual(response.status_code, 400)
        provider.assert_not_called()

    def test_launch_area_news_foreign_key_allowed_but_other_area_is_blocked(self):
        state = State.objects.create(name='Test State')
        district = District.objects.create(name='Test District', state=state)
        allowed = PinCode.objects.create(code='600073', district=district)
        other = PinCode.objects.create(code='600100', district=district)
        validate_payload({'pincode': str(allowed.pk)}, resolve_ids=True)
        with self.assertRaises(ValidationError):
            validate_payload({'pincode': str(other.pk)}, resolve_ids=True)


class LaunchDiscoveryTests(TestCase):
    def setUp(self):
        self.local = User.objects.create_user(username='local-shop', pincode='600073', user_type='shop')
        self.other = User.objects.create_user(username='outside-shop', pincode='600100', user_type='shop')
        for index, user in enumerate([self.local, self.other]):
            CompanyProfile.objects.create(user=user, company_name=user.username,
                company_id=f'POLICY{index}', industry='Shop')
            Job.objects.create(posted_by=user, title=user.username, description='Job details ' * 12,
                location='Selaiyur', pincode=user.pincode, collar_type='blue', category='Helper',
                status='active', is_approved=True, job_plan='free', latitude=12.9, longitude=80.1)
            LocalOffer.objects.create(owner=user, business_name=user.username,
                title=user.username, discount_text='10%', is_active=True)

    def test_public_jobs_and_businesses_never_leak_other_pincodes(self):
        self.assertEqual(list(public_jobs().values_list('posted_by_id', flat=True)), [self.local.pk])
        self.assertEqual(list(public_businesses().values_list('user_id', flat=True)), [self.local.pk])
        self.assertEqual(User.objects.get(pk=self.other.pk).pincode, '600100')

    def test_offer_filters_and_all_area_search_stay_in_launch_area(self):
        response = self.client.get('/advertise/', {'format': 'json', 'pincode': ''})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([offer['name'] for offer in response.json()['offers'].values()], ['local-shop'])
        self.assertEqual(self.client.get('/offers/%s/store/' % self.other.local_offers.first().pk).status_code, 404)

    def test_public_pages_render_with_fixed_service_area(self):
        for path in ['/', '/register/', '/jobs/', '/businesses/', '/advertise/',
                     '/portal/', '/portal/events/', '/vouchers/marketplace/', '/news/']:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertIn(response.status_code, [200, 302])

    def test_existing_other_area_accounts_cannot_create_implicit_location_offers(self):
        self.client.force_login(self.other)
        count = LocalOffer.objects.count()
        self.assertEqual(self.client.post('/offers/post/', {'title': 'New offer'}).status_code, 400)
        self.assertEqual(LocalOffer.objects.count(), count)
