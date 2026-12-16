from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import ParentMessage, ParentMessageSettings, Profile, Teacher


class ParentMessageTests(TestCase):
    data = {'sender_name': 'أبو محمد', 'body': 'كل عام وأنتم بخير', 'emoji': '🌹'}

    def setUp(self):
        ParentMessageSettings.objects.create(pk=1, enabled=True)

    def login(self, role='admin'):
        user = User.objects.create_user(role + '_x')
        Profile.objects.create(user=user, role=role)
        self.client.force_login(user)

    def test_disabled_hides_and_rejects(self):
        self.login()
        self.client.post(reverse('parent_messages_manage'), {'action': 'disable'})
        self.assertNotContains(self.client.get(reverse('dashboard')), 'id="pm-bar"')
        self.assertNotContains(self.client.get(reverse('home')), 'pm-dialog')
        self.client.post(reverse('parent_message_send'), self.data)
        self.assertEqual(ParentMessage.objects.count(), 0)
        self.client.post(reverse('parent_messages_manage'), {'action': 'enable'})
        self.assertContains(self.client.get(reverse('dashboard')), 'id="pm-bar"')

    def test_delete_all(self):
        self.client.post(reverse('parent_message_send'), self.data)
        self.login()
        self.client.post(reverse('parent_messages_manage'), {'action': 'delete_all'})
        self.assertEqual(ParentMessage.objects.count(), 0)

    def test_send_then_approve_then_show(self):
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

    def test_ticker_on_public_and_teacher_pages(self):
        ParentMessage.objects.create(sender_name='أم يزن', body='شكراً لكم', is_approved=True)
        self.assertContains(self.client.get(reverse('home')), 'id="pm-bar"')
        user = User.objects.create_user('t2')
        Profile.objects.create(user=user, role='teacher')
        Teacher.objects.create(user=user, full_name='معلم')
        self.client.force_login(user)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'id="pm-bar"')
        self.assertNotContains(response, 'id="pm-write"')

    def test_ticker_on_admin_dashboard(self):
        user = User.objects.create_user('boss2')
        Profile.objects.create(user=user, role='admin')
        self.client.force_login(user)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'id="pm-bar"')
        self.assertContains(response, reverse('parent_messages_manage'))
