from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import Professor

User = get_user_model()
PASSWORD = "Test-pass-2026"


def make_user(username, role):
    return User.objects.create_user(username=username, password=PASSWORD, role=role)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user("prof", User.Role.PROFESSOR)

    def test_login_page_is_displayed(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Log in")

    def test_login_with_valid_credentials(self):
        response = self.client.post(reverse("accounts:login"), {"username": "prof", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:home"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_with_wrong_password_shows_error(self):
        response = self.client.post(reverse("accounts:login"), {"username": "prof", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Incorrect username or password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_empty_fields_is_refused(self):
        response = self.client.post(reverse("accounts:login"), {"username": "", "password": ""})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout(self):
        self.client.login(username="prof", password=PASSWORD)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class HomeRedirectTests(TestCase):
    def assert_home_redirects(self, role, expected_url_name):
        make_user("user", role)
        self.client.login(username="user", password=PASSWORD)
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, reverse(expected_url_name), fetch_redirect_response=False)

    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next=/")

    def test_professor_goes_to_my_modules(self):
        self.assert_home_redirects(User.Role.PROFESSOR, "grades:my_modules")

    def test_coordinator_goes_to_dashboard(self):
        self.assert_home_redirects(User.Role.COORDINATOR, "stats:dashboard")

    def test_student_goes_to_student_grades(self):
        self.assert_home_redirects(User.Role.STUDENT, "academics:student_grades")

    def test_admin_goes_to_administration(self):
        self.assert_home_redirects(User.Role.ADMIN, "admin:index")


class RoleAccessTests(TestCase):
    def login_as(self, role):
        user = make_user("user", role)
        if role == User.Role.PROFESSOR:
            Professor.objects.create(user=user)
        self.client.login(username="user", password=PASSWORD)

    def test_anonymous_user_cannot_open_protected_page(self):
        url = reverse("grades:my_modules")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_student_cannot_open_professor_page(self):
        self.login_as(User.Role.STUDENT)
        response = self.client.get(reverse("grades:my_modules"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")

    def test_professor_cannot_open_coordinator_page(self):
        self.login_as(User.Role.PROFESSOR)
        response = self.client.get(reverse("stats:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_coordinator_cannot_open_student_portal(self):
        self.login_as(User.Role.COORDINATOR)
        response = self.client.get(reverse("academics:student_grades"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_open_coordinator_dashboard(self):
        self.login_as(User.Role.ADMIN)
        response = self.client.get(reverse("stats:dashboard"))
        self.assertEqual(response.status_code, 200)

    def test_professor_can_open_own_home_page(self):
        self.login_as(User.Role.PROFESSOR)
        response = self.client.get(reverse("grades:my_modules"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My modules")


class UserModelTests(TestCase):
    def test_new_user_is_student_by_default(self):
        user = User.objects.create_user(username="new", password=PASSWORD)
        self.assertEqual(user.role, User.Role.STUDENT)

    def test_superuser_is_always_admin(self):
        user = User.objects.create_superuser(username="root", password=PASSWORD, email="root@example.com")
        self.assertEqual(user.role, User.Role.ADMIN)
