from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Profile


class WelcomePageThemeTests(TestCase):
    def test_signed_in_home_has_theme_and_share_button(self):
        user = User.objects.create_user('theme-admin', password='x-pass-123')
        Profile.objects.create(user=user, role='admin')
        self.client.force_login(user)
        for name in ('home', 'dashboard'):
            response = self.client.get(reverse(name))
            self.assertContains(response, 'class="calm-dash"')
            self.assertContains(response, 'data-app-share>')

    def test_public_home_offers_sharing_without_member_theme(self):
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'data-app-share>')
        self.assertNotContains(response, 'class="calm-dash"')
