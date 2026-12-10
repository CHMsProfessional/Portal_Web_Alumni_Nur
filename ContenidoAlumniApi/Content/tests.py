from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch
from urllib.parse import urlsplit
from uuid import uuid4

import jwt
from django.conf import settings as django_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from Content.models import Comunidad, ConversacionComunidad, Noticia
from Content.services.foundry import FoundryUnavailable
from Content.services.herramientas_portal import HerramientasPortal, contexto_pagina


def image_file():
    data = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(data, format="PNG")
    return SimpleUploadedFile("mini.png", data.getvalue(), content_type="image/png")


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class PortalTests(TestCase):
    def setUp(self):
        self.client = APIClient(HTTP_HOST="localhost")
        self.sign_in()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = override_settings(MEDIA_ROOT=temp.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def sign_in(self, account=11, alumni=37, admin=True):
        user = SimpleNamespace(id=account, alumni_id=alumni, is_admin=admin, is_authenticated=True)
        self.client.force_authenticate(user=user, token={"is_admin": admin})

    def test_catalog_content_crud_and_media(self):
        cases = [
            ("curso", {"titulo": "Curso", "responsable": "Docente", "fecha_inicio": "2027-01-02"}, "titulo", "imagen_portada"),
            ("evento", {"titulo": "Evento", "fecha_inicio": "2027-01-02T12:00:00Z"}, "titulo", "imagen_portada"),
            ("noticia", {"titulo": "Noticia", "contenido": "Aviso"}, "titulo", "imagen"),
            ("documento", {"nombre": "Informe", "tipo": "INFORME", "autor": "Prueba",
                "archivo_documento": SimpleUploadedFile("informe.txt", b"Documento de prueba")}, "nombre", "imagen_portada"),
            ("servicioalumni", {"nombre": "Servicio", "descripcion": "Disponible", "tipo": "otros"}, "nombre", None),
            ("testimonios", {"titulo": "Testimonio", "contenido": "Texto"}, "titulo", "imagen"),
            ("comunidad", {"nombre": "Comunidad"}, "nombre", "imagen_portada"),
        ]
        for route, fields, title_field, photo in cases:
            with self.subTest(route=route):
                if photo:
                    fields[photo] = image_file()
                base = f"/api/{route}/"
                saved = self.client.post(base, fields, format="multipart")
                self.assertEqual(saved.status_code, 201, saved.data)
                detail = f"{base}{saved.data['id']}/"
                self.assertEqual(self.client.get(detail).status_code, 200)
                if photo:
                    from urllib.parse import urlsplit
                    media = self.client.get(urlsplit(saved.data[photo]).path)
                    self.assertEqual(media.status_code, 200)
                    self.assertTrue(b"".join(media.streaming_content).startswith(b"\x89PNG"))
                update = {title_field: "Modificado"}
                if photo:
                    update[photo] = image_file()
                with self.captureOnCommitCallbacks(execute=True):
                    changed = self.client.patch(detail, update, format="multipart")
                self.assertEqual(changed.status_code, 200, changed.data)
                self.assertEqual(self.client.get(detail).data[title_field], "Modificado")
                if photo:
                    self.assertEqual(self.client.get(urlsplit(saved.data[photo]).path).status_code, 404)
                with self.captureOnCommitCallbacks(execute=True):
                    self.assertIn(self.client.delete(detail).status_code, [200, 204])
                if photo:
                    self.assertEqual(self.client.get(urlsplit(changed.data[photo]).path).status_code, 404)
                self.assertEqual(self.client.get(detail).status_code, 404)

    def test_event_json_arrays(self):
        event = self.client.post("/api/evento/", {"titulo": "Encuentro", "fecha_inicio": "2027-01-02T12:00:00Z",
            "usuarios": [], "carreras": []}, format="json")
        self.assertEqual(event.status_code, 201, event.data)
        changed = self.client.patch(f"/api/evento/{event.data['id']}/", {"usuarios": [], "carreras": []}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)

    def test_news_visibility_in_detail_lists_hub_counts_and_images(self):
        group = Comunidad.objects.create(nombre="Grupo de prueba", usuarios=[37])
        now = timezone.now()
        def article(title, **fields):
            return Noticia.objects.create(titulo=title, contenido="Texto", imagen=image_file(), **fields)

        home = article("Inicio")
        draft = article("Borrador", publicado=False)
        community = article("Grupo", destino="COMUNIDAD", comunidad=group)
        later = article("Próxima", destino="COMUNIDAD", comunidad=group, fecha_inicio_publicacion=now + timedelta(days=1))
        old = article("Anterior", fecha_fin_publicacion=now - timedelta(days=1))
        articles = [home, draft, community, later, old]
        list_url = "/api/noticia/"
        hub_url = f"/api/comunidad/{group.pk}/"

        for role, expected, group_count in [
            ("admin", articles, 1), ("member", [home, community], 1), ("outsider", [home], 0), ("guest", [home], 0),
        ]:
            with self.subTest(role=role):
                client = APIClient(HTTP_HOST="localhost")
                if role != "guest":
                    claims = {"user_id": 37 if role == "outsider" else 11,
                              "user_alumni_id": 82 if role == "outsider" else 37,
                              "token_type": "access", "is_admin": role == "admin",
                              "exp": now + timedelta(minutes=5)}
                    token = jwt.encode(claims, django_settings.SECRET_KEY, algorithm="HS256")
                    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
                response = client.get(list_url)
                self.assertSetEqual({a["id"] for a in response.data}, {a.pk for a in expected})
                self.assertIn("private", response["Cache-Control"])
                group_response = client.get(hub_url + "noticias/")
                self.assertSetEqual({a["id"] for a in group_response.data["noticias"]},
                                    {a.pk for a in expected if a.comunidad_id})
                hub = client.get(hub_url + "hub/").data
                self.assertEqual(len(hub["noticias"]), group_count)
                self.assertEqual(hub["comunidad"]["total_noticias_publicadas"], group_count)
                for item in articles:
                    detail = client.get(f"{list_url}{item.pk}/")
                    image_url = item.imagen.url
                    if item in expected:
                        self.assertEqual(detail.status_code, 200)
                        self.assertEqual("creado_por_id" in detail.data, role == "admin")
                        self.assertEqual("fecha_inicio_publicacion" in detail.data, role == "admin")
                        self.assertEqual("orden" in detail.data, role == "admin")
                        self.assertEqual("privada=1" in detail.data["imagen"], item != home)
                        image_url = detail.data["imagen"]
                    else:
                        self.assertEqual(detail.status_code, 404)
                    media = client.get(urlsplit(image_url).path)
                    self.assertEqual(media.status_code, 200 if item in expected else 404)
                    if media.streaming:
                        self.assertTrue(b"".join(media.streaming_content).startswith(b"\x89PNG"))
        self.sign_in(admin=False)
        group.activo = False
        group.save(update_fields=["activo"])
        self.assertEqual(self.client.get(f"{list_url}{community.pk}/").status_code, 404)
        self.assertEqual(self.client.get(community.imagen.url).status_code, 404)

    @patch("Content.api.avisos_publicacion.validate_carrera_ids", return_value=[])
    @patch("Content.api.avisos_publicacion.notificar_publicacion", return_value={"enviados": 1, "fallidos": 0})
    def test_news_mail_respects_publication_and_membership(self, notify, validar):
        group = Comunidad.objects.create(nombre="Grupo", usuarios=[37])
        payload = {"titulo": "Aviso", "contenido": "Noticia", "destino": "COMUNIDAD", "comunidad": group.pk,
                   "notify_registered": True, "carreras": [5]}
        base = "/api/noticia/"
        for hidden in [{"publicado": False}, {"fecha_inicio_publicacion": timezone.now() + timedelta(days=1)},
                       {"fecha_fin_publicacion": timezone.now() - timedelta(days=1)}]:
            response = self.client.post(base, {**payload, **hidden}, format="json")
            self.assertEqual(response.status_code, 400)
        notify.assert_not_called()
        self.assertFalse(Noticia.objects.exists())
        saved = self.client.post(base, payload, format="json")
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(notify.call_args.kwargs["alumni_ids"], [37])
        self.assertEqual(self.client.patch(f"{base}{saved.data['id']}/", {
            "destino": "HOME", "comunidad": None, "notify_registered": True
        }, format="json").status_code, 200)
        self.assertIsNone(notify.call_args.kwargs["alumni_ids"])

    @patch("Content.api.avisos_publicacion.validate_carrera_ids", return_value=[])
    @patch("Content.api.avisos_publicacion.notificar_publicacion", return_value={"sin_confirmar": True})
    def test_aviso_curso_seleccion_edicion_y_multipart(self, avisar, validar):
        base = "/api/curso/"
        datos = {"titulo": "Taller", "responsable": "Docente", "fecha_inicio": timezone.localdate(),
                 "carreras": "[5, 7, 5]", "imagen_portada": image_file()}
        respuesta = self.client.post(base, datos)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["carreras"], [5, 7])
        self.assertEqual(respuesta.data["notificacion"], {"sin_confirmar": True})
        self.assertEqual(avisar.call_args.kwargs["tipo"], "curso")
        self.assertEqual(avisar.call_args.kwargs["carrera_ids"], [5, 7])
        url = f"{base}{respuesta.data['id']}/"
        self.assertNotIn("notificacion", self.client.patch(url, {"titulo": "Editado"}, format="json").data)
        self.assertEqual(self.client.patch(url, {"carreras": "[]"}).data["carreras"], [])
        self.assertEqual(self.client.patch(url, {"notify_registered": True}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"estado": "CANCELADO", "carreras": [5], "notify_registered": True}, format="json").status_code, 400)
        self.assertEqual(avisar.call_count, 1)

    @override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1)
    def test_chat_membership_history_upload_edit_delete(self):
        community = Comunidad.objects.create(nombre="Sala de prueba", usuarios=[37])
        self.sign_in(admin=False)
        room = self.client.post("/api/conversaciones/", {"comunidad": community.pk, "titulo": "Tema", "imagen": image_file()})
        self.assertEqual(room.status_code, 201, room.data)
        room_id = room.data["id"]
        saved = self.client.post("/api/mensajes-conversacion/", {"conversacion": room_id, "imagen": image_file()})
        self.assertEqual(saved.status_code, 201, saved.data)
        self.assertEqual(saved.data["autor_id"], 11)
        signed_url = saved.data["imagen"]
        image = self.client.get(signed_url)
        self.assertEqual(image.status_code, 200)
        self.assertTrue(b"".join(image.streaming_content))
        self.assertEqual(self.client.get(signed_url.partition("?")[0]).status_code, 404)
        url = f"/api/mensajes-conversacion/{saved.data['id']}/"
        self.assertEqual(self.client.patch(url, {"contenido": "Editado"}, format="json").status_code, 200)
        history = f"/api/conversaciones/{room_id}/mensajes/"
        self.assertEqual(self.client.get(history).data["mensajes"][0]["contenido"], "Editado")
        self.sign_in(account=37, alumni=88, admin=False)
        self.assertEqual(self.client.get(history).status_code, 403)
        self.assertEqual(self.client.get("/api/mensajes-conversacion/").data, [])
        self.sign_in()
        closed = self.client.post(f"/api/conversaciones/{room_id}/cerrar/")
        self.assertEqual(closed.data["conversacion"]["estado"], "CERRADA")
        self.assertEqual(self.client.post("/api/mensajes-conversacion/", {"conversacion": room_id, "contenido": "X"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/conversaciones/{room_id}/reabrir/").data["conversacion"]["estado"], "ABIERTA")
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get(signed_url).status_code, 404)
        self.assertEqual(self.client.get(history).data["mensajes"], [])
        self.assertEqual(self.client.get("/api/mensajes-conversacion/").data, [])
        self.assertEqual(self.client.delete(f"/api/conversaciones/{room_id}/").status_code, 204)

    def test_community_chat(self):
        room = Comunidad.objects.create(nombre="General", usuarios=[37])
        saved = self.client.post("/api/mensajes/", {"comunidad": room.id, "imagen": image_file()})
        self.assertEqual(saved.status_code, 201, saved.data)
        url = f"/api/mensajes/{saved.data['id']}/"
        self.assertEqual(self.client.patch(url, {"contenido": "Corregido"}).status_code, 200)
        self.sign_in(account=37, alumni=79, admin=False)
        self.assertEqual(self.client.get("/api/mensajes/").data, [])
        self.sign_in()
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get("/api/mensajes/").data, [])

    @patch("Content.api.comunidad_viewset.get_users_batch")
    def test_member_directory_and_room_summaries_follow_membership(self, get_users):
        community = Comunidad.objects.create(nombre="Mi comunidad", usuarios=[37, 42])
        room = ConversacionComunidad.objects.create(comunidad=community, titulo="Tema privado", creador_id=11, imagen=image_file())
        profile = {"id": 42, "carrera_nombre": "Diseño", "is_admin": True,
                   "user": {"id": 54, "first_name": "Elena", "last_name": "Paz", "username": "elena",
                            "email": "elena@example.test"}}
        get_users.return_value = [profile]
        base = f"/api/comunidad/{community.pk}/"
        rooms = "/api/conversaciones/"
        for role in ("admin", "member", "guest", "outsider", "member", "admin"):
            with self.subTest(role=role):
                client = self.client
                if role == "guest":
                    client = APIClient(HTTP_HOST="localhost")
                else:
                    self.sign_in(account=37 if role == "outsider" else 11,
                                 alumni=24 if role == "outsider" else 37, admin=role == "admin")
                directory = client.get(base + "miembros_detalle/")
                allowed = role in ("member", "admin")
                self.assertEqual(directory.status_code, 200 if allowed else 403)
                if allowed:
                    row = directory.data["usuarios"][0]
                    self.assertEqual(row["user"]["first_name"], "Elena")
                    self.assertEqual("email" in row["user"], role == "admin")
                    self.assertEqual("is_admin" in row, role == "admin")
                self.assertEqual(client.get(f"{rooms}{room.pk}/").status_code, 200 if allowed else 404)
                for response in (client.get(rooms).data, client.get(base + "hub/").data["conversaciones"],
                                 client.get(base + "conversaciones/").data["conversaciones"]):
                    self.assertEqual(len(response), int(allowed))
                    if allowed:
                        self.assertTrue(response[0]["puede_escribir"])
                        self.assertIn("privada=1", response[0]["imagen"])
                group_data = client.get(base).data
                self.assertEqual("usuarios" in group_data, role == "admin")
                self.assertEqual(group_data["total_conversaciones"], int(allowed))
                media = client.get(room.imagen.url)
                self.assertEqual(media.status_code, 200 if allowed else 404)
                if media.streaming:
                    self.assertTrue(b"".join(media.streaming_content))
        self.assertEqual(get_users.call_count, 3)
        community.usuarios = []
        community.save(update_fields=["usuarios"])
        self.sign_in(admin=False)
        self.assertEqual(self.client.get(base + "miembros_detalle/").status_code, 403)

    @patch("Content.views.asistente.ask_foundry")
    def test_assistant_private_history_and_retry(self, ask):
        url = "/api/asistente/"
        ask.return_value = ("resp-1", "Primera respuesta", ["Guía"])
        payload = {"pregunta": "Hola", "solicitud": str(uuid4())}
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 201)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 200)
        ask.assert_called_once_with("Hola", None, ANY, "Portal Alumni", ANY)
        ask.side_effect = FoundryUnavailable("test")
        self.assertEqual(self.client.post(url, {"solicitud": str(uuid4()), "pregunta": "Más"}, format="json").status_code, 503)
        ask.assert_called_with("Más", "resp-1", ANY, "Portal Alumni", ANY)
        self.assertEqual(len(self.client.get(url).data), 1)
        self.sign_in(account=12)
        self.assertEqual(self.client.get(url).data, [])
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).status_code, 401)

    @patch("Content.services.herramientas_portal.get_authenticated_user")
    def test_asistente_solo_consulta_inscripciones_del_perfil_actual(self, obtener):
        from Content.models import Curso

        request = SimpleNamespace(user=SimpleNamespace(id=11))
        obtener.return_value = ({"id": 37, "user": {"id": 11, "first_name": "Alba", "last_name": "Prueba",
                                "email": "prueba@example.invalid"}, "carrera_nombre": "Ingeniería"}, 200)
        tool = HerramientasPortal(request)
        self.assertEqual(tool.ejecutar("mi_perfil", {}), {"nombre": "Alba Prueba", "carrera": "Ingeniería"})
        comunidad = Comunidad.objects.create(nombre="Grupo propio", usuarios=[37])
        Comunidad.objects.create(nombre="Otro grupo", usuarios=[11])
        datos = {"responsable": "Docente", "fecha_inicio": "2027-01-02"}
        curso = Curso.objects.create(titulo="Curso propio", inscritos=[37], **datos)
        otro = Curso.objects.create(titulo="Curso disponible", inscritos=[11], **datos)
        for tipo, esperado in [("comunidades", comunidad.nombre), ("cursos", curso.titulo)]:
            self.assertEqual(tool.ejecutar("mis_inscripciones", {"tipo": tipo, "pagina": 1}),
                             {"tipo": tipo, "pagina": 1, "total": 1, "resultados": [esperado]})
        self.assertIn("error", tool.ejecutar("mis_inscripciones", {"tipo": "cursos", "pagina": 1, "usuario_id": 11}))
        self.assertIn("error", tool.ejecutar("abrir_seccion", {"seccion": "/admin"}))
        self.assertEqual(contexto_pagina("/perfil?usuario_id=11"), "Portal Alumni")
        tool.ejecutar("buscar_cursos", {"texto": "Curso", "inscripcion": True})
        self.assertEqual([a["id"] for a in tool.acciones if a["destino"] == "inscripcion"], [otro.pk])
        otro.refresh_from_db()
        self.assertEqual(otro.inscritos, [11])
        obtener.assert_called_once_with(request)
        obtener.return_value = ({"id": 37, "user": {"id": 12}}, 200)
        self.assertIn("error", HerramientasPortal(request).ejecutar("mi_perfil", {}))

    @patch("Content.services.foundry.requests.Session")
    @patch("Content.services.foundry.credential")
    def test_asistente_recupera_una_conversacion_remota_vencida(self, credentials, session_factory):
        from Content.services.foundry import ask_foundry

        credentials.return_value.get_token.return_value.token = "demo"
        session = session_factory.return_value.__enter__.return_value
        previous_ids = []
        entradas = []

        def respond(url, *, json, **kwargs):
            previous_ids.append(json.get("previous_response_id"))
            entradas.append(str(json["input"]))
            if len(previous_ids) == 1:
                return Mock(status_code=400, json=lambda: {"error": {"code": "previous_response_not_found"}})
            return Mock(status_code=200, json=lambda: {"id": "nuevo", "status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "Hola"}]}]})

        session.post.side_effect = respond
        with patch.dict("os.environ", {"AZURE_EXISTING_AIPROJECT_ENDPOINT": "https://proyecto.example.invalid",
                                       "AZURE_EXISTING_AGENT_ID": "prueba:1"}):
            self.assertEqual(ask_foundry("Hola", "anterior", None, "Inicio", [("Tema previo", "Becas")]), ("nuevo", "Hola", []))
        self.assertEqual(previous_ids, ["anterior", None])
        self.assertNotIn("Becas", entradas[0])
        self.assertIn("Becas", entradas[1])

    @patch("Content.views.asistente.ask_foundry")
    def test_hilos_aislados_reintento_y_reanudacion(self, ask):
        from Content.models import HiloAsistente, TurnoAsistente

        lista = "/api/asistente/hilos/"
        llamadas = []

        def responder(pregunta, anterior, herramientas, pagina_actual, historial):
            llamadas.append((anterior, list(historial)))
            return "resp-" + pregunta, "Sobre " + pregunta, []

        ask.side_effect = responder

        def enviar(url, pregunta, solicitud=None):
            return self.client.post(url, {"solicitud": solicitud or str(uuid4()), "pregunta": pregunta}, format="json")

        original = enviar("/api/asistente/", "Original").data["hilo"]
        self.assertEqual(self.client.get(lista).data["hilos"][0]["id"], original)
        inicio = str(uuid4())
        a = enviar(lista, "Primer tema", inicio).data["hilo"]
        self.assertEqual(enviar(lista, "Primer tema", inicio).data["hilo"], a)
        self.assertEqual(enviar(lista, "Otra pregunta", inicio).status_code, 409)
        b = enviar(lista, "Segundo tema").data["hilo"]
        self.assertEqual(llamadas, [(None, []), (None, []), (None, [])])
        url = f"{lista}{a}/"
        enviar(url, "Continuar")
        self.assertEqual(llamadas[-1], ("resp-Primer tema", [("Primer tema", "Sobre Primer tema")]))
        TurnoAsistente.objects.filter(hilo_id=a).update(agente="version-anterior")
        enviar(url, "Retomar")
        self.assertEqual(llamadas[-1], (None, [("Continuar", "Sobre Continuar"), ("Primer tema", "Sobre Primer tema")]))
        self.assertEqual([h["id"] for h in self.client.get(lista).data["hilos"]], [a, b, original])
        self.assertEqual([t["pregunta"] for t in self.client.get("/api/asistente/").data], ["Original"])
        self.assertEqual([t["pregunta"] for t in self.client.get(f"{lista}{b}/").data["turnos"]], ["Segundo tema"])
        self.sign_in(account=12)
        self.assertEqual(self.client.get(lista).data["hilos"], [])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(enviar(url, "Retomar").status_code, 404)
        ask.side_effect = FoundryUnavailable("test")
        self.assertEqual(enviar(lista, "Consulta").status_code, 503)
        self.assertFalse(HiloAsistente.objects.filter(usuario_id=12).exists())

    def test_historial_paginado_recupera_todos_los_mensajes(self):
        from Content.models import HiloAsistente, TurnoAsistente

        lista = "/api/asistente/hilos/"
        hilo = HiloAsistente.objects.create(usuario_id=11)
        def turn(thread, i):
            return TurnoAsistente(hilo=thread, solicitud=uuid4(), pregunta=str(i), respuesta="ok", respuesta_remota="r")

        TurnoAsistente.objects.bulk_create([turn(hilo, i) for i in range(45)])
        url = f"{lista}{hilo.pk}/"
        recientes = self.client.get(url).data
        anteriores = self.client.get(url, {"antes": recientes["siguiente"]}).data
        self.assertIsNone(anteriores["siguiente"])
        self.assertEqual([int(t["pregunta"]) for t in anteriores["turnos"] + recientes["turnos"]], list(range(45)))
        self.assertEqual(self.client.get(url, {"antes": "invalido"}).status_code, 400)
        hilos = HiloAsistente.objects.bulk_create([HiloAsistente(usuario_id=11, inicio=uuid4()) for _ in range(21)])
        TurnoAsistente.objects.bulk_create([turn(h, i) for i, h in enumerate(hilos)])
        pagina1 = self.client.get(lista).data
        pagina2 = self.client.get(lista, {"antes": pagina1["siguiente"]}).data
        self.assertIsNone(pagina2["siguiente"])
        self.assertEqual([h["id"] for h in pagina1["hilos"] + pagina2["hilos"]], [h.pk for h in reversed(hilos)] + [hilo.pk])

    def test_gestion_hilos_propios(self):
        from Content.models import HiloAsistente, TurnoAsistente
        h = HiloAsistente.objects.create(usuario_id=11)
        t = TurnoAsistente.objects.create(hilo=h, solicitud=uuid4(), pregunta="Nombre inicial", respuesta="Respuesta", respuesta_remota="demo")
        lista = "/api/asistente/hilos/"
        url = f"{lista}{h.pk}/"
        self.sign_in(account=12, admin=True)
        self.assertEqual(self.client.patch(url, {"titulo": "Ajeno"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.sign_in(admin=False)
        for nombre in ["   ", "a" * 86, None]:
            self.assertEqual(self.client.patch(url, {"titulo": nombre}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"titulo": "  Mi   defensa "}, format="json").data["titulo"], "Mi defensa")
        self.assertEqual(self.client.get(lista).data["hilos"][0]["titulo"], "Mi defensa")
        self.assertEqual(self.client.get(url).data["turnos"][0]["respuesta"], "Respuesta")
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(TurnoAsistente.objects.filter(pk=t.pk).exists())

    def test_autoria_y_moderacion_en_conversaciones(self):
        from Content.models import MensajeConversacion, MensajeComunidad
        c = Comunidad.objects.create(nombre="Foro de prueba", usuarios=[37, 46, 51])
        sala = ConversacionComunidad.objects.create(comunidad=c, titulo="Mentorías", creador_id=11)
        m = MensajeConversacion.objects.create(conversacion=sala, autor_id=12, contenido="Original")
        general = MensajeComunidad.objects.create(comunidad=c, autor_id=12, contenido="General")
        url = f"/api/mensajes-conversacion/{m.pk}/"
        chat = f"/api/mensajes/{general.pk}/"
        for account, perfil, admin in [(11, 37, False), (13, 51, True), (13, 51, False)]:
            self.sign_in(account=account, alumni=perfil, admin=admin)
            for endpoint in (url, chat):
                self.assertEqual(self.client.patch(endpoint, {"contenido": "Cambio ajeno"}, format="json").status_code, 403)
            if account != 11:
                self.assertEqual(self.client.delete(url).status_code, 403)
        self.sign_in(account=12, alumni=46, admin=False)
        for endpoint in (url, chat):
            self.assertEqual(self.client.patch(endpoint, {"contenido": "Cambio propio"}, format="json").status_code, 200)
        self.sign_in(account=11, alumni=37, admin=False)
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)

    @patch("Content.services.herramientas_portal.get_authenticated_user")
    def test_recomendaciones_fichas_y_disponibilidad(self, obtener):
        from Content.models import Curso
        request = SimpleNamespace(user=SimpleNamespace(id=11, alumni_id=37, is_admin=False), data={})
        obtener.return_value = ({"id": 37, "user": {"id": 11}, "carrera_nombre": "Estadística"}, 200)
        base = {"responsable": "Docente", "fecha_inicio": timezone.localdate()}
        objetivo = Curso.objects.create(titulo="Datos para el empleo", descripcion="Taller de Python y estadística.", **base)
        Curso.objects.create(titulo="Otra materia", **base)
        Curso.objects.create(titulo="Curso inscrito", inscritos=[37], **base)
        Curso.objects.create(titulo="Vencido", fecha_fin=timezone.localdate()-timedelta(days=1), **base)
        Curso.objects.create(titulo="Cancelado", estado="CANCELADO", **base)
        herramienta = HerramientasPortal(request)
        cat = herramienta.ejecutar("buscar_cursos", {"texto": "", "inscripcion": False, "disponibles": True, "pagina": 1})
        self.assertEqual(cat["total"], 2)
        herramienta.acciones.clear()
        opciones = herramienta.ejecutar("recomendar_cursos", {"intereses": "Python"})["opciones"]
        self.assertEqual(opciones[0]["titulo"], objetivo.titulo)
        self.assertEqual(len(opciones), 2)
        self.assertEqual(herramienta.acciones, [])
        self.assertIn("error", herramienta.ejecutar("ofrecer_cursos", {"opciones": [98]}))
        self.assertEqual(herramienta.ejecutar("ofrecer_cursos", {"opciones": [1]})["cursos_ofrecidos"], [objetivo.titulo])
        self.assertEqual(herramienta.acciones[0]["id"], objetivo.pk)
        herramienta.acciones.clear()
        herramienta.completar_botones_recomendados(f"Te sugiero **{objetivo.titulo}**.")
        self.assertEqual(herramienta.acciones, [{"destino": "curso", "etiqueta": objetivo.titulo, "id": objetivo.pk}])
        request.data["pagina"] = f"/cursos/detalle/{objetivo.pk}"
        ficha = herramienta.ejecutar("pagina_actual", {})["curso"]
        self.assertEqual(ficha["descripcion"], objetivo.descripcion)
        self.assertNotIn("inscritos", ficha)
        grupo = Comunidad.objects.create(nombre="Privado", usuarios=[99])
        noticia = Noticia.objects.create(titulo="Solo miembros", contenido="Privado", destino="COMUNIDAD", comunidad=grupo)
        request.data["pagina"] = f"/noticias/{noticia.pk}"
        self.assertIn("error", herramienta.ejecutar("pagina_actual", {}))
