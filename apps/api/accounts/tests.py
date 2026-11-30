"""Recette HTTP des comptes : session, CSRF, identité et vérification."""

import hashlib
import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import EmailVerification, StudentProfile
from exams.test_engine import exam_fixture

User = get_user_model()
PASSWORD = "Orbite!Lecture-7294"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class AccountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)
        self.payload = {
            "email": "Etudiant@example.test",
            "password": PASSWORD,
            "display_name": "Alex",
        }

    def request(self, path, data=None, method="post", client=None):
        client = client or self.client
        csrf = client.get("/api/v1/auth/csrf/").data["csrf_token"]
        return getattr(client, method)(
            "/api/v1/auth/" + path + "/",
            data or {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    def register(self):
        self.assertEqual(self.request("register", self.payload).status_code, 202)
        return User.objects.get(email="etudiant@example.test")

    def token(self):
        return re.search(r"token=([\w-]+)", mail.outbox[-1].body).group(1)

    def signin(self, confirm=True):
        # Connexion réservée aux adresses confirmées : on confirme d’abord avec le lien reçu.
        if confirm and not StudentProfile.objects.filter(user__email=self.payload["email"], email_verified_at__isnull=False).exists():
            self.assertEqual(self.request("verify", {"token": self.token()}).status_code, 200)
        return self.request(
            "login", {"email": self.payload["email"], "password": PASSWORD}
        )

    def test_registration_hashes_password_and_never_returns_verification_secret(self):
        user = self.register()
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotEqual(user.password, PASSWORD)
        self.assertIsNone(user.student_profile.email_verified_at)
        token = self.token()
        self.assertEqual(
            EmailVerification.objects.get(user=user).digest,
            hashlib.sha256(token.encode()).hexdigest(),
        )
        again = self.request("register", self.payload)
        self.assertNotIn(token, str(again.data))
        # Adresse déjà inscrite : l’étudiant est prévenu, aucun nouveau compte ni message.
        self.assertEqual((again.status_code, again.data["taken"]), (400, True))
        self.assertEqual(User.objects.filter(email__iexact=self.payload["email"]).count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_csrf_required_even_anonymous_registration_login_verification(self):
        for path in ["register", "login", "verify"]:
            self.assertEqual(
                self.client.post(f"/api/v1/auth/{path}/", self.payload).status_code, 403
            )

    def test_weak_password_rejected_without_account(self):
        for password in ["123456789012", "password", "short"]:
            self.assertEqual(
                self.request(
                    "register", {**self.payload, "password": password}
                ).status_code,
                400,
            )
        self.assertEqual(User.objects.count(), 0)

    def test_case_insensitive_email_unique_database_and_api(self):
        self.register()
        self.assertEqual(
            self.request(
                "register", {**self.payload, "email": "ETUDIANT@example.test"}
            ).status_code,
            400,
        )
        self.assertEqual(User.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                username="duplicate", email="ETUDIANT@example.test"
            )

    def test_verify_expires_and_is_single_use(self):
        user = self.register()
        token = self.token()
        self.assertEqual(self.request("verify", {"token": token}).status_code, 200)
        self.assertEqual(self.request("verify", {"token": token}).status_code, 400)
        self.assertIsNotNone(StudentProfile.objects.get(user=user).email_verified_at)
        self.assertEqual(EmailVerification.objects.count(), 0)

    def test_expired_and_invalid_links_do_not_verify(self):
        self.register()
        EmailVerification.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(
            self.request("verify", {"token": self.token()}).status_code, 400
        )
        self.assertEqual(self.request("verify", {"token": "x" * 43}).status_code, 400)
        self.assertIsNone(StudentProfile.objects.get().email_verified_at)

    def test_link_is_bound_to_the_email_it_was_sent_to(self):
        user = self.register()
        token = self.token()
        user.email = "changed@example.test"
        user.save(update_fields=["email"])
        self.assertEqual(self.request("verify", {"token": token}).status_code, 400)
        self.assertIsNone(StudentProfile.objects.get().email_verified_at)

    def test_admin_email_change_does_not_keep_verified_status(self):
        user = self.register()
        self.signin()
        self.assertTrue(self.client.get("/api/v1/auth/profile/").data["email_verified"])
        user.email = "changed@example.test"
        user.save(update_fields=["email"])
        self.assertFalse(
            self.client.get("/api/v1/auth/profile/").data["email_verified"]
        )

    def test_session_rotation_profile_and_logout(self):
        self.register()
        session = self.client.session
        session["probe"] = True
        session.save()
        self.client.cookies["sessionid"] = session.session_key
        before = session.session_key
        response = self.signin()
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(before, self.client.cookies["sessionid"].value)
        self.assertTrue(self.client.cookies["sessionid"]["httponly"])
        self.assertEqual(self.client.cookies["sessionid"]["expires"], "")
        self.assertEqual(self.client.cookies["sessionid"]["samesite"], "Lax")
        self.assertEqual(
            self.request(
                "profile", {"display_name": "Alexandra", "is_staff": True}, "patch"
            ).data["display_name"],
            "Alexandra",
        )
        self.assertFalse(User.objects.get().is_staff)
        self.assertEqual(self.request("logout").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/profile/").status_code, 403)

    def test_wrong_and_inactive_credentials_generic(self):
        user = self.register()
        wrong = self.request("login", {"email": user.email, "password": "wrong"})
        absent = self.request(
            "login", {"email": "absent@example.test", "password": "wrong"}
        )
        self.assertEqual(wrong.data, absent.data)
        user.is_active = False
        user.save()
        self.assertEqual(self.signin().status_code, 400)

    def test_unverified_cannot_sign_in_then_verified_can_start(self):
        user = self.register()
        reviewer = User.objects.create_user(username="reviewer-test-only")
        exam = exam_fixture(user, reviewer)
        refused = self.signin(confirm=False)
        self.assertEqual((refused.status_code, refused.data["unverified"]), (403, True))
        self.assertEqual(self.client.get("/api/v1/auth/profile/").status_code, 403)
        self.assertEqual(self.signin().status_code, 200)
        csrf = self.client.get("/api/v1/auth/csrf/").data["csrf_token"]
        url = f"/api/v1/exams/{exam.pk}/attempts/"
        self.assertEqual(
            self.client.post(url, {}, HTTP_X_CSRFTOKEN=csrf).status_code, 201
        )

    def test_resend_rotates_with_cooldown(self):
        self.register()
        old = self.token()
        # Sans être connecté : le lien se redemande avec l’adresse, réponse identique si elle est inconnue.
        resend = {"email": self.payload["email"]}
        first = self.request("verification/resend", resend)
        self.assertEqual(self.request("verification/resend", {"email": "absent@example.test"}).data, first.data)
        self.assertEqual(len(mail.outbox), 1)
        EmailVerification.objects.update(
            created_at=timezone.now() - timedelta(seconds=61)
        )
        self.request("verification/resend", resend)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.request("verify", {"token": old}).status_code, 400)
        self.assertEqual(
            self.request("verify", {"token": self.token()}).status_code, 200
        )

    def test_foreign_profile_never_returned_and_private_attempt_list(self):
        user = self.register()
        other = User.objects.create_user(username="other", email="other@example.test")
        StudentProfile.objects.create(user=other, display_name="Confidentiel")
        self.signin()
        self.assertEqual(
            self.client.get(f"/api/v1/auth/profile/?user={other.pk}").data["id"],
            user.pk,
        )
        self.assertEqual(self.client.get("/api/v1/attempts/").data["count"], 0)
        stranger = APIClient()
        self.assertEqual(stranger.get("/api/v1/attempts/").status_code, 403)

    def test_mail_failure_rolls_back_registration(self):
        with patch(
            "accounts.emails.EmailMultiAlternatives.send", side_effect=RuntimeError("mail indisponible")
        ):
            with self.assertRaises(RuntimeError):
                self.register()
        self.assertEqual(User.objects.count(), 0)

    def test_account_responses_not_cached(self):
        self.assertIn(
            "no-store", self.client.get("/api/v1/auth/csrf/")["Cache-Control"]
        )

    def test_foreign_origin_rejected_with_valid_csrf(self):
        csrf = self.client.get("/api/v1/auth/csrf/").data["csrf_token"]
        response = self.client.post(
            "/api/v1/auth/register/",
            self.payload,
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_ORIGIN="https://foreign.example.test",
        )
        self.assertEqual(response.status_code, 403)

    def test_rate_limit_on_anonymous_auth(self):
        from .views import AuthAnonThrottle

        with patch.object(AuthAnonThrottle, "rate", "1/hour"):
            self.assertEqual(
                self.request(
                    "login", {"email": "missing@example.test", "password": PASSWORD}
                ).status_code,
                400,
            )
            self.assertEqual(
                self.request(
                    "login", {"email": "missing@example.test", "password": PASSWORD}
                ).status_code,
                429,
            )

    def test_public_catalogue_skill_filter_and_private_pagination(self):
        user = self.register()
        reviewer = User.objects.create_user(username="catalogue-reviewer")
        exam_fixture(user, reviewer)
        self.assertEqual(
            self.client.get("/api/v1/exams/?skill=reading&limit=1").data["count"], 1
        )
        self.assertEqual(
            self.client.get("/api/v1/exams/?skill=listening").data["count"], 0
        )
        self.assertEqual(
            self.client.get("/api/v1/exams/?skill=unknown").status_code, 400
        )
        self.signin()
        data = self.client.get("/api/v1/attempts/?limit=1&offset=0").data
        self.assertEqual(data["results"], [])


class AdminEmailLoginTests(TestCase):
    def test_admin_accepts_email_instead_of_technical_username(self):
        user = get_user_model().objects.create_user(
            "student-technique", "Equipe@Example.test", "Mot-de-passe-solide-42", is_staff=True
        )
        page = self.client.get("/admin/login/")
        self.assertContains(page, "Adresse e-mail")
        refused = self.client.post("/admin/login/", {"username": "equipe@example.test", "password": "faux-mot-de-passe"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(refused.status_code, 200)
        response = self.client.post("/admin/login/?next=/admin/", {"username": "equipe@example.test", "password": "Mot-de-passe-solide-42", "next": "/admin/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
