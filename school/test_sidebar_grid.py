from django.contrib.auth.models import User
from school.models import Profile
from django.test import TestCase
from django.urls import reverse


class SidebarGridTests(TestCase):
    def test_signed_in_pages_include_new_menu(self):
        user = User.objects.create_user('menu_admin', password='x-Strong-pass-1')
        Profile.objects.create(user=user, role='admin')
        self.client.force_login(user)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'sidebar_grid.js')
        self.assertContains(response, 'id="sidebarNav"')

    def test_anonymous_home_has_no_menu(self):
        self.assertNotContains(self.client.get(reverse('home')), 'sidebar_grid.js')
