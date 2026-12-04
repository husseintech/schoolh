import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import fcm
from .models import Message, Notification, Profile, PushSubscription

TOKEN = 'abc123:APA91b' + 'x' * 60


class AndroidAppPushTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('appuser', password='Strong-pass-12345')
        Profile.objects.get_or_create(user=self.user, defaults={'role': 'teacher'})

    def post(self, client, token):
        return client.post(reverse('push_subscribe_native'), json.dumps({'token': token}),
                           content_type='application/json')

    def test_registration_requires_login_csrf_and_valid_token(self):
        self.assertEqual(self.post(Client(), TOKEN).status_code, 302)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(self.post(strict, TOKEN).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.post(self.client, 'bad token/../x').status_code, 400)
        self.assertEqual(self.post(self.client, TOKEN).status_code, 200)
        self.assertEqual(PushSubscription.objects.get().endpoint, 'fcm:' + TOKEN)
        self.client.logout()
        self.assertFalse(PushSubscription.objects.exists())

    @override_settings(VAPID_PUBLIC_KEY='', VAPID_PRIVATE_KEY='', FIREBASE_SERVICE_ACCOUNT=json.dumps(
        {'project_id': 'p', 'client_email': 'a@b.c', 'private_key': 'k'}))
    def test_notification_reaches_app_and_dead_token_is_removed(self):
        PushSubscription.objects.create(user=self.user, endpoint='fcm:' + TOKEN, p256dh='', auth='')

        class Gone:
            status_code = 404
            text = 'UNREGISTERED'

        with patch.object(fcm, 'access_token', return_value='t'), patch.object(fcm.requests, 'post', return_value=Gone()) as post:
            with self.captureOnCommitCallbacks(execute=True):
                Notification.objects.create(user=self.user, title='تنبيه', message='نص')
        sent = post.call_args.kwargs['json']['message']
        self.assertEqual(sent['token'], TOKEN)
        self.assertEqual(sent['android']['notification']['sound'], 'school_chime')
        self.assertFalse(PushSubscription.objects.exists())

    @override_settings(VAPID_PUBLIC_KEY='', VAPID_PRIVATE_KEY='', FIREBASE_SERVICE_ACCOUNT=json.dumps(
        {'project_id': 'p', 'client_email': 'a@b.c', 'private_key': 'k'}))
    def test_new_message_alerts_only_the_recipient_without_the_text(self):
        sender = User.objects.create_user('sender', password='Strong-pass-12345', first_name='أحمد')
        PushSubscription.objects.create(user=self.user, endpoint='fcm:' + TOKEN, p256dh='', auth='')
        PushSubscription.objects.create(user=sender, endpoint='fcm:' + TOKEN + 'other', p256dh='', auth='')

        class Sent:
            status_code = 200
            text = ''

        with patch.object(fcm, 'access_token', return_value='t'), patch.object(fcm.requests, 'post', return_value=Sent()) as post:
            with self.captureOnCommitCallbacks(execute=True):
                msg = Message.objects.create(sender=sender, recipient=self.user, subject='اجتماع', content='نص سري')
            with self.captureOnCommitCallbacks(execute=True):
                msg.is_read = True
                msg.save()
        self.assertEqual(post.call_count, 1)
        sent = post.call_args.kwargs['json']['message']
        self.assertEqual(sent['token'], TOKEN)
        self.assertIn('أحمد', sent['notification']['title'])
        self.assertEqual(sent['notification']['body'], 'اجتماع')
        self.assertNotIn('نص سري', json.dumps(sent, ensure_ascii=False))
        self.assertEqual(sent['android']['notification']['sound'], 'school_chime')
        self.assertEqual(sent['android']['notification']['tag'], f'm{msg.pk}')
        self.assertEqual(sent['data']['url'], f'/messages/{msg.pk}/read/')

    def test_access_token_signs_a_valid_assertion(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()

        class Ok:
            def raise_for_status(self):
                pass

            def json(self):
                return {'access_token': 'zzz', 'expires_in': 3600}

        with patch.object(fcm.requests, 'post', return_value=Ok()) as post:
            self.assertEqual(fcm.access_token({'client_email': 'sign@test', 'private_key': pem}), 'zzz')
        self.assertEqual(post.call_args.kwargs['data']['assertion'].count('.'), 2)
