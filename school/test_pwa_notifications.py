import json
import uuid
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .app_models import AppInstall
from .models import Notification, Profile, PushSubscription
from .push import endpoint_allowed


class PwaNotificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('boss', password='x-pass-123')
        Profile.objects.create(user=self.admin, role='admin')
        self.teacher = User.objects.create_user('teach', password='x-pass-123')
        Profile.objects.create(user=self.teacher, role='teacher')

    def track(self, device, event):
        return self.client.post(reverse('app_track'), json.dumps(
            {'device': device, 'event': event, 'platform': 'android'}), content_type='application/json')

    def test_install_counted_once_per_device(self):
        device = str(uuid.uuid4())
        for event in ('click', 'installed', 'installed'):
            self.assertEqual(self.track(device, event).status_code, 200)
        self.assertEqual(AppInstall.objects.filter(installed_at__isnull=False).count(), 1)
        self.assertContains(self.client.get(reverse('home')), 'data-app-install')

    def test_tracking_keeps_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse('app_track'), '{}', content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_only_push_services_accepted(self):
        self.assertTrue(endpoint_allowed('https://fcm.googleapis.com/fcm/send/abc'))
        for bad in ('http://fcm.googleapis.com/x', 'https://127.0.0.1/x', 'https://fcm.googleapis.com.evil.com/x'):
            self.assertFalse(endpoint_allowed(bad))

    def test_subscription_removed_on_logout(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse('push_subscribe'), json.dumps(
            {'endpoint': 'https://fcm.googleapis.com/fcm/send/abc', 'keys': {'p256dh': 'a', 'auth': 'b'}}),
            content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.client.get(reverse('logout'))
        self.assertFalse(PushSubscription.objects.exists())

    def test_list_keeps_unread_until_opened(self):
        note = Notification.objects.create(user=self.teacher, title='تعميم')
        self.client.force_login(self.teacher)
        self.client.get(reverse('notification_list'))
        self.assertEqual(self.client.get(reverse('notification_state')).json()['count'], 1)
        self.client.get(reverse('notification_read', args=[note.pk]))
        self.assertEqual(self.client.get(reverse('notification_state')).json()['count'], 0)
        self.assertNotContains(self.client.get(reverse('notification_list')), 'list-group-item-action')

    @override_settings(VAPID_PUBLIC_KEY='pub', VAPID_PRIVATE_KEY='priv')
    def test_broadcast_pushes_and_is_manager_only(self):
        PushSubscription.objects.create(
            user=self.teacher, endpoint='https://fcm.googleapis.com/fcm/send/t', p256dh='a', auth='b')
        data = {'audience': 'teachers', 'title': 'اجتماع', 'message': 'غداً'}
        self.client.force_login(self.teacher)
        self.client.post(reverse('notification_broadcast'), data)
        self.assertFalse(Notification.objects.exists())
        self.client.force_login(self.admin)
        with mock.patch('pywebpush.webpush') as send, self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('notification_broadcast'), data)
        self.assertEqual(Notification.objects.get().user, self.teacher)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.client.get(reverse('notification_broadcast')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_stats')).status_code, 200)
