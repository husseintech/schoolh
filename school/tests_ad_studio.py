from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from school.ad_studio_views import _direct_image_url
from school.models import Profile


class AdStudioTests(TestCase):
    def _login(self, role):
        user = User.objects.create_user(username=f"u_{role}", password="test-pass-123")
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
