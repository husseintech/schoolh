from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from school.ad_studio_views import _direct_image_url
from school.models import Profile, UserPermission
from school.views import permission_sections


class AdStudioTests(TestCase):
    def _login(self, role):
        user, _ = User.objects.get_or_create(username=f"u_{role}")
        Profile.objects.update_or_create(user=user, defaults={"role": role})
        self.client.force_login(User.objects.get(pk=user.pk))

    def test_admin_sees_text_to_poster_studio(self):
        self._login("admin")
        response = self.client.get(reverse("school_ad_studio"))
        self.assertContains(response, 'id="noticeText"')
        self.assertContains(response, "school/js/notice_studio.js")
        self.assertNotContains(response, 'id="publishForm"')

    def test_other_roles_are_refused(self):
        self._login("teacher")
        self.assertEqual(self.client.get(reverse("school_ad_studio")).status_code, 403)
        self.assertEqual(self.client.get(reverse("ad_studio_logo")).status_code, 403)

    def test_logo_missing_returns_404(self):
        self._login("admin")
        self.assertEqual(self.client.get(reverse("ad_studio_logo")).status_code, 404)

    def test_fixed_page_lets_any_admin_publish_without_exposing_token(self):
        self._login("admin")
        env = {"META_PAGE_ID": "123", "META_PAGE_ACCESS_TOKEN": "secret-token", "META_PUBLISH_ENABLED": "true"}
        with patch.dict("os.environ", env):
            response = self.client.get(reverse("school_ad_studio"))
            self.assertContains(response, 'id="publishForm"')
            self.assertNotContains(response, "secret-token")
            with patch("school.facebook_ad_views.requests.post") as post:
                post.return_value.json.return_value = {"id": "1"}
                self.client.post(reverse("facebook_publish_announcement"), {
                    "confirm_publish": "yes", "message": "x",
                    "image_data": "data:image/png;base64,iVBORw0KGgo=",
                })
        self.assertIn("/123/photos", post.call_args.args[0])

    def test_github_logo_link_is_fetched_from_raw_host(self):
        self.assertEqual(
            _direct_image_url("https://github.com/o/r/blob/master/logo.jpeg?raw=true"),
            "https://raw.githubusercontent.com/o/r/master/logo.jpeg",
        )

    def _grant(self, actions):
        self._login("teacher")
        user = User.objects.get(username="u_teacher")
        UserPermission.objects.update_or_create(user=user, defaults={"permissions": {"ad_studio": actions}})

    def test_teacher_with_view_designs_but_cannot_publish_or_link(self):
        self._grant(["view"])
        env = {"META_PAGE_ID": "123", "META_PAGE_ACCESS_TOKEN": "secret-token", "META_PUBLISH_ENABLED": "true"}
        with patch.dict("os.environ", env):
            response = self.client.get(reverse("school_ad_studio"))
            self.assertContains(response, 'id="noticeText"')
            self.assertNotContains(response, 'id="publishForm"')
            self.assertNotContains(response, "ربط صفحة فيسبوك")
            self.assertEqual(self.client.post(reverse("facebook_publish_announcement")).status_code, 403)
        self.assertEqual(self.client.get(reverse("facebook_connect")).status_code, 403)

    def test_teacher_with_publish_permission_can_publish(self):
        self._grant(["view", "publish"])
        env = {"META_PAGE_ID": "123", "META_PAGE_ACCESS_TOKEN": "secret-token", "META_PUBLISH_ENABLED": "true"}
        with patch.dict("os.environ", env), patch("school.facebook_ad_views.requests.post") as post:
            post.return_value.json.return_value = {"id": "1"}
            self.assertContains(self.client.get(reverse("school_ad_studio")), 'id="publishForm"')
            self.client.post(reverse("facebook_publish_announcement"), {
                "confirm_publish": "yes", "message": "x", "image_data": "data:image/png;base64,iVBORw0KGgo=",
            })
        self.assertTrue(post.called)

    def test_permission_is_listed_in_account_matrix(self):
        section = next(s for s in permission_sections() if s["key"] == "ad_studio")
        self.assertEqual([a["key"] for a in section["actions"]], ["view", "publish"])

    def test_sidebar_link_follows_permission(self):
        self._grant(["view"])
        link = reverse("school_ad_studio")
        self.assertContains(self.client.get(reverse("my_account")), link)
        self._grant_none()
        self.assertNotContains(self.client.get(reverse("my_account")), link)

    def _grant_none(self):
        UserPermission.objects.filter(user__username="u_teacher").update(permissions={"ad_studio": []})


class PrivacyPageTests(TestCase):
    def test_public_without_login(self):
        response = self.client.get("/privacy/")
        self.assertContains(response, "SchoolHH Ads")
