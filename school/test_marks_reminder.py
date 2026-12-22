from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import marks_reminder
from .models import Notification, Profile, StudentMark
from . import test_marks_teachers as base
from .test_marks_teachers import teacher

POPUP = 'id="marksReminder"'


class MarksReminderTests(TestCase):
    setUp = base.MarksTeachersTests.setUp

    def send(self):
        self.client.force_login(User.objects.get(username='mt_admin'))
        return self.client.post(reverse('marks_remind'), follow=True)

    def test_dashboard_button_is_for_principal_only(self):
        self.assertContains(self.client.get(reverse('dashboard')), 'id="marksRemindModal"')
        vice = User.objects.create_user('vice')
        Profile.objects.update_or_create(user=vice, defaults={'role': 'vice_principal'})
        self.client.force_login(vice)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'id="marksRemindModal"')
        for user in (vice, self.math_t.user):
            self.client.force_login(user)
            self.assertEqual(self.client.post(reverse('marks_remind')).status_code, 302)
        self.assertFalse(Notification.objects.exists())

    def test_preview_lists_recipients_and_sends_nothing(self):
        teacher('o', 'معلم آخر')
        page = self.client.get(reverse('marks_remind'))
        self.assertContains(page, 'معلم الرياضيات')
        self.assertContains(page, 'غير محدد في جدول الحصص')
        self.assertNotContains(page, 'معلم آخر')
        self.assertFalse(Notification.objects.exists())

    def test_send_reaches_only_teachers_with_gaps(self):
        teacher('o', 'معلم آخر')
        with patch.object(marks_reminder, 'enqueue') as push:
            self.assertContains(self.send(), 'تم إرسال التذكير إلى 2 معلماً')
            self.assertEqual(push.call_count, 2)
        note = Notification.objects.get(user=self.math_t.user)
        self.assertIn('5أ — الرياضيات', note.message)
        self.assertNotIn('العربية', note.message)
        self.send()                                                  # التكرار لا يراكم غير المقروء
        self.assertEqual(Notification.objects.filter(user=self.math_t.user, is_read=False).count(), 1)

    def test_popup_once_per_login_with_own_gaps_only(self):
        self.client.force_login(self.math_t.user)
        self.assertNotContains(self.client.get(reverse('home')), POPUP)        # لا تذكير بعد
        self.send()
        self.client.force_login(self.math_t.user)
        page = self.client.get(reverse('home'))                                # المعلم يدخل على الرئيسية
        self.assertContains(page, POPUP)
        self.assertContains(page, 'بقي عليك من العلامات ما يلي')
        self.assertContains(page, 'الرياضيات — 5أ')
        self.assertContains(page, 'مدير المدرسة حسين حمامدة')
        self.assertNotContains(page, 'اللغة العربية — 5أ')
        self.assertNotContains(self.client.get(reverse('dashboard')), POPUP)   # لا تتكرر أثناء التصفح
        self.assertContains(self.client.get(marks_reminder.REMINDER_LINK), POPUP)   # فتح الإشعار نفسه
        self.client.logout()
        self.client.force_login(self.math_t.user)
        self.assertContains(self.client.get(reverse('dashboard')), POPUP)      # دخول جديد

    def test_popup_stops_when_complete_or_expired(self):
        self.send()
        StudentMark.objects.create(student=self.students5[2], school_year='2026-2027', semester=1, subject='الرياضيات',
                                   exam_type='نصف الفصل الأول', mark=15)
        self.client.force_login(self.math_t.user)
        self.assertNotContains(self.client.get(reverse('home')), POPUP)
        Notification.objects.update(created_at=timezone.now() - timedelta(days=marks_reminder.REMINDER_DAYS, hours=1))
        self.client.force_login(self.ar_t.user)
        self.assertNotContains(self.client.get(reverse('home')), POPUP)
