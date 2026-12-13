from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Profile


class ExitCardsTests(TestCase):
    def _login(self, role):
        user = User.objects.create_user(role, password='x-Test-12345')
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        self.client.force_login(User.objects.get(pk=user.pk))

    def test_admin_can_open_and_student_list_links_to_it(self):
        self._login('admin')
        url = reverse('student_exit_cards')
        self.assertContains(self.client.get(url), 'بطاقة خروج / دخول')
        self.assertContains(self.client.get(reverse('student_list')), url)

    def test_student_is_redirected(self):
        self._login('student')
        self.assertEqual(self.client.get(reverse('student_exit_cards')).status_code, 302)
