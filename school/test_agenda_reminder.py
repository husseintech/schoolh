from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Agenda, Profile

POPUP = 'id="agendaReminder"'


class AgendaReminderTests(TestCase):
    def setUp(self):
        self.admin = self.user('ag_admin', 'admin')
        self.today = timezone.localdate()
        self.client.force_login(self.admin)

    def user(self, name, role):
        user = User.objects.create_user(name)
        Profile.objects.update_or_create(user=user, defaults={'role': role})
        return User.objects.get(pk=user.pk)

    def task(self, title='متابعة الغياب', days=0, **extra):
        return Agenda.objects.create(title=title, due_date=self.today + timedelta(days=days), **extra)

    def test_today_task_shows_on_every_load_until_completed(self):
        task = self.task(description='دفاتر المعلمين')
        for _ in range(2):
            for page in ('dashboard', 'student_list'):
                self.assertContains(self.client.get(reverse(page)), POPUP)
        self.assertContains(self.client.get(reverse('dashboard')), 'دفاتر المعلمين')
        self.client.post(reverse('complete_agenda', args=[task.id]), {'completion_note': 'تم'})
        task.refresh_from_db()
        self.assertEqual((task.is_completed, task.completion_note), (True, 'تم'))
        self.assertNotContains(self.client.get(reverse('dashboard')), POPUP)

    def test_other_days_and_done_tasks_do_not_show(self):
        self.task(days=-1)
        self.task(days=1)
        self.task(is_completed=True)
        self.assertNotContains(self.client.get(reverse('dashboard')), POPUP)

    def test_only_principal_sees_it(self):
        self.task()
        for role in ('vice_principal', 'secretary', 'teacher'):
            self.client.force_login(self.user('ag_' + role, role))
            self.assertNotContains(self.client.get(reverse('dashboard'), follow=True), POPUP)

    def test_hidden_in_print_and_title_is_escaped(self):
        self.task(title='<script>x</script>')
        self.assertNotContains(self.client.get(reverse('agenda_list') + '?print=all'), POPUP)
        page = self.client.get(reverse('dashboard'))
        self.assertContains(page, '&lt;script&gt;x')
        self.assertNotContains(page, '<script>x</script>')
