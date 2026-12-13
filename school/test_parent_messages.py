import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import ParentMessage, Profile


def on(day, month=12):
    return mock.patch('django.utils.timezone.localdate', return_value=datetime.date(2026, month, day))


class ParentMessageTests(TestCase):
    data = {'sender_name': 'أبو محمد', 'body': 'كل عام وأنتم بخير', 'emoji': '🌹'}

    def test_closed_outside_window(self):
        with on(13):
            self.assertNotContains(self.client.get(reverse('home')), 'pm-dialog')
            self.client.post(reverse('parent_message_send'), self.data)
        self.assertEqual(ParentMessage.objects.count(), 0)

    def test_send_then_approve_then_show(self):
        with on(14):
            self.client.post(reverse('parent_message_send'), self.data)
            self.assertNotContains(self.client.get(reverse('home')), 'كل عام وأنتم بخير')
            admin = User.objects.create_user('boss')
            Profile.objects.create(user=admin, role='admin')
            self.client.force_login(admin)
            self.client.post(reverse('parent_messages_manage'), {'action': 'approve_all'})
            self.assertEqual(len(self.client.get(reverse('home')).context['pm']['items']), 1)

    def test_teacher_cannot_moderate(self):
        user = User.objects.create_user('t')
        Profile.objects.create(user=user, role='teacher')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('parent_messages_manage')).status_code, 403)

    def test_deleted_from_17(self):
        with on(14):
            self.client.post(reverse('parent_message_send'), self.data)
        ParentMessage.objects.update(created_at=datetime.datetime(2026, 12, 14, 9, tzinfo=datetime.timezone.utc))
        with on(17):
            self.client.get(reverse('home'))
        self.assertEqual(ParentMessage.objects.count(), 0)
