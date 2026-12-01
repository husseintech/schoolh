from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Profile, SchoolInfo, SupportTeacherAttendance, Teacher
from .support_education_views import _distance_m

LAT, LON = 31.4500, 35.0900  # test school position


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class SupportAttendanceGpsTests(TestCase):
    def setUp(self):
        SchoolInfo.objects.create(name_ar='م', name_en='S', principal_name='p', national_number='1',
                                  latitude=LAT, longitude=LON)
        self.user = User.objects.create_user('sup1', password='x', first_name='معلم')
        Profile.objects.create(user=self.user, role='support_teacher')
        self.teacher = Teacher.objects.create(user=self.user, full_name='معلم مساند')
        admin = User.objects.create_user('adm', password='x')
        Profile.objects.create(user=admin, role='admin')
        self.admin = admin
        self.url = reverse('support_teacher_attendance')

    def _post(self, lat, lon, acc='20', day='2026-12-01'):
        self.client.force_login(self.user)
        return self.client.post(self.url, {'attendance_date': day, 'latitude': lat,
                                           'longitude': lon, 'accuracy': acc})

    def test_distance_helper(self):
        self.assertLess(_distance_m(LAT, LON, LAT, LON), 0.01)
        # ~0.001 deg latitude is about 111 m
        self.assertAlmostEqual(_distance_m(LAT, LON, LAT + 0.001, LON), 111, delta=2)

    def test_inside_radius_records(self):
        self._post(LAT + 0.0005, LON)  # ~55 m
        self.assertEqual(SupportTeacherAttendance.objects.count(), 1)

    def test_outside_radius_rejected(self):
        self._post(LAT + 0.005, LON)  # ~555 m
        self.assertEqual(SupportTeacherAttendance.objects.count(), 0)

    def test_missing_location_rejected(self):
        self._post('', '')
        self.assertEqual(SupportTeacherAttendance.objects.count(), 0)

    def test_weak_accuracy_rejected(self):
        self._post(LAT, LON, acc='500')
        self.assertEqual(SupportTeacherAttendance.objects.count(), 0)

    def test_school_without_coordinates_rejected(self):
        SchoolInfo.objects.update(latitude=None, longitude=None)
        self._post(LAT, LON)
        self.assertEqual(SupportTeacherAttendance.objects.count(), 0)

    def test_duplicate_day_not_repeated(self):
        self._post(LAT, LON)
        self._post(LAT, LON)
        self.assertEqual(SupportTeacherAttendance.objects.count(), 1)

    def test_admin_manual_add_needs_no_gps(self):
        self.client.force_login(self.admin)
        url = reverse('admin_support_teacher_attendance')
        self.client.post(url, {'action': 'add', 'teacher_id': self.teacher.id, 'year': 2026, 'month': 12,
                               'attendance_date': '2026-12-02', 'check_in_time': '07:30',
                               'check_out_time': '14:30'})
        self.assertTrue(SupportTeacherAttendance.objects.filter(
            teacher=self.teacher, attendance_date=date(2026, 12, 2)).exists())

    def test_admin_page_lists_missing_days_and_full_report(self):
        SupportTeacherAttendance.objects.create(teacher=self.teacher, attendance_date=date(2026, 11, 1))
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('admin_support_teacher_attendance'),
                               {'teacher_id': self.teacher.id, 'year': 2026, 'month': 11})
        self.assertEqual(resp.status_code, 200)
        dates = [d['date'] for d in resp.context['missing_days']]
        self.assertNotIn(date(2026, 11, 1), dates)   # recorded
        self.assertIn(date(2026, 11, 2), dates)      # Monday, missing
        self.assertNotIn(date(2026, 11, 6), dates)   # Friday
        self.assertContains(resp, 'تقرير شامل لكل الأشهر')
        full = self.client.get(reverse('admin_support_teacher_attendance_full'), {'teacher_id': self.teacher.id})
        self.assertEqual(full.status_code, 200)
        self.assertEqual(full.context['total_days'], 1)
