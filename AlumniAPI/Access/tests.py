from django.contrib.auth.models import User
from django.test import TestCase

from Access.models import Carrera, UserAlumni


class SuperuserProfileSignalsTests(TestCase):
	def test_creates_user_alumni_for_superuser(self):
		superuser = User.objects.create_superuser(
			username="signal-admin",
			email="signal-admin@example.com",
			password="StrongPassword123!",
		)

		profile = UserAlumni.objects.get(user=superuser)

		self.assertEqual(profile.carrera.codigo, "SIN")
		self.assertEqual(profile.carrera.nombre, "Sin Especificar")


class CarreraCatalogTests(TestCase):
	def test_seeded_default_career_has_description(self):
		carrera = Carrera.objects.get(codigo="SIN")

		self.assertTrue(carrera.descripcion)
		self.assertTrue(carrera.activo)

class AccountManagementTests(TestCase):
    def test_directory_returns_contact_information_only_to_its_owner_and_admins(self):
        from rest_framework.test import APIClient

        client = APIClient(HTTP_HOST="localhost")
        admin = User.objects.create_superuser(username="qa-staff", email="staff@example.test")
        own = User.objects.create_user(username="member", email="member@example.test")
        owner, _ = UserAlumni.objects.get_or_create(user=own)
        staff = UserAlumni.objects.get(user=admin)
        client.force_authenticate(user=own)
        directory = "/api/userAlumni/"
        self.assertEqual(client.get(f"{directory}{staff.pk}/").status_code, 403)
        batch = client.get(directory, {"ids": f"{staff.pk},{owner.pk}"}).data["encontrados"]
        for profile in batch:
            self.assertEqual("email" in profile["user"], profile["id"] == owner.pk)
            self.assertEqual("is_admin" in profile, profile["id"] == owner.pk)
        self.assertEqual(client.get(f"{directory}me/").data["user"]["email"], own.email)
        client.force_authenticate(user=admin)
        self.assertEqual(client.get(f"{directory}{owner.pk}/").data["user"]["email"], own.email)

    def test_aviso_por_carrera_y_miembros(self):
        from django.conf import settings
        from django.core import mail
        from unittest.mock import patch
        from rest_framework.test import APIClient

        api = APIClient(HTTP_HOST="localhost")
        admin = User.objects.create_superuser(username="editor")
        carrera = Carrera.objects.create(codigo="QA", nombre="Carrera de prueba")
        otra = Carrera.objects.get(codigo="SIN")
        for nombre, destino, activa, area in [
            ("uno", "uno@example.test", True, carrera), ("duplicado", "UNO@example.test", True, carrera),
            ("otra", "otra@example.test", True, otra), ("baja", "baja@example.test", False, carrera),
        ]:
            usuario = User.objects.create_user(username=nombre, email=destino, is_active=activa)
            UserAlumni.objects.update_or_create(user=usuario, defaults={"carrera": area})
        perfil = UserAlumni.objects.get(user__username="uno")
        api.force_authenticate(user=perfil.user)
        url = "/api/userAlumni/notificar-nueva-noticia/"
        datos = {"titulo": "Prueba", "contenido": "Contenido", "carrera_ids": [carrera.pk]}
        self.assertEqual(api.post(url, datos, format="json").status_code, 403)
        api.force_authenticate(user=admin)
        for campos in ({"carrera_ids": []}, {"carrera_ids": None}, {"alumni_ids": None}):
            self.assertEqual(api.post(url, {**datos, **campos}, format="json").status_code, 400)
        self.assertEqual(api.post(url, {"titulo": "Aviso"}, format="json").status_code, 400)
        self.assertEqual(api.post(url, {**datos, "alumni_ids": []}, format="json").data["enviados"], 0)
        for tipo, filtro, asunto in [("noticia", {}, "Nueva noticia"), ("curso", {"alumni_ids": [perfil.pk]}, "Nuevo curso")]:
            resp = api.post(url, {**datos, **filtro, "tipo": tipo}, format="json")
            self.assertEqual(resp.data, {"status": "ok", "enviados": 1, "no_enviados": []})
            mensaje = mail.outbox[-1]
            self.assertEqual(mensaje.subject, asunto + ": Prueba")
            self.assertEqual(mensaje.to, ["uno@example.test"])
            self.assertEqual(mensaje.from_email, settings.DEFAULT_FROM_EMAIL)
            self.assertIn("Contenido", mensaje.body.splitlines())
        with patch("Access.api.user_alumni_viewset.get_connection", side_effect=OSError("SMTP")):
            resp = api.post(url, datos, format="json")
            self.assertEqual(resp.data, {"status": "incompleto", "enviados": 0, "no_enviados": ["uno@example.test"]})

    def test_admin_user_and_career_lifecycle(self):
        from rest_framework.test import APIClient

        client = APIClient(HTTP_HOST="localhost")
        admin = User.objects.create_superuser(username="qa-manager", password="test-only-32-chars-admin-password")
        client.force_authenticate(user=admin)
        career = client.post("/api/carrera/", {"codigo": "QA", "nombre": "Carrera temporal", "descripcion": "Prueba"}, format="json")
        self.assertEqual(career.status_code, 201, career.data)
        career_url = f"/api/carrera/{career.data['id']}/"
        self.assertEqual(client.patch(career_url, {"nombre": "Carrera editada"}, format="json").status_code, 200)
        for number, is_admin in enumerate([False, True]):
            username = f"qa-user-{number}"
            created = client.post("/api/userAlumni/", {"username": username, "password": "only-for-tests-123",
                        "carrera": career.data["id"], "is_admin": is_admin}, format="json")
            self.assertEqual(created.status_code, 201, created.data)
            url = f"/api/userAlumni/{created.data['id']}/"
            self.assertEqual(client.put(url, {"first_name": "Nombre editado"}, format="json").status_code, 200)
            result = client.get(url).data
            self.assertEqual(result["user"]["first_name"], "Nombre editado")
            self.assertEqual(result["is_admin"], is_admin)
            self.assertEqual(client.delete(url).status_code, 204)
            self.assertFalse(User.objects.filter(username=username).exists())
        self.assertEqual(client.delete(career_url).status_code, 204)
