import logging
from uuid import UUID

from django.db import OperationalError, transaction
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from Content.auth import JWTAuthentication
from Content.models.Asistente import HiloAsistente, TurnoAsistente
from Content.services.foundry import FoundryUnavailable, agent_reference, ask_foundry
from Content.services.herramientas_portal import HerramientasPortal, contexto_pagina

logger = logging.getLogger(__name__)


class LimiteAsistente(SimpleRateThrottle):
    rate = "12/min"
    scope = "asistente"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.id}


def public_turn(turn):
    return {"solicitud": str(turn.solicitud), "pregunta": turn.pregunta,
            "respuesta": turn.respuesta, "fuentes": turn.fuentes, "acciones": turn.acciones}


def pagina(qs, clave, antes, cantidad):
    if antes is not None:
        try:
            cursor = int(antes)
            if not 0 < cursor <= 2**63 - 1:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"antes": "El cursor no es válido."})
        qs = qs.filter(**{f"{clave}__lt": cursor})
    filas = list(qs.order_by(f"-{clave}")[:cantidad + 1])
    siguiente = getattr(filas[cantidad - 1], clave) if len(filas) > cantidad else None
    return filas[:cantidad], siguiente


@method_decorator(never_cache, name="dispatch")
class AsistenteView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [LimiteAsistente]

    def get(self, request, hilo_id=None, lista=False):
        propios = HiloAsistente.objects.filter(usuario_id=request.user.id)
        antes = request.query_params.get("antes")
        if lista:
            turnos = TurnoAsistente.objects.filter(hilo=OuterRef("pk"))
            reciente = turnos.order_by("-pk")
            hilos = propios.annotate(
                ultimo=Subquery(reciente.values("pk")[:1]),
                actualizado=Subquery(reciente.values("creado")[:1]),
                apertura=Subquery(turnos.order_by("pk").values("pregunta")[:1]),
            ).filter(ultimo__isnull=False)
            filas, siguiente = pagina(hilos, "ultimo", antes, 20)
            return Response({"hilos": [{"id": h.pk, "titulo": h.titulo or " ".join(h.apertura.split())[:85],
                                        "actualizado": h.actualizado} for h in filas], "siguiente": siguiente})
        if hilo_id is None:
            # El cliente anterior siempre ve su conversación original.
            turnos = TurnoAsistente.objects.filter(hilo__usuario_id=request.user.id, hilo__inicio__isnull=True)
        else:
            turnos = get_object_or_404(propios, pk=hilo_id).turnos.all()
        filas, siguiente = pagina(turnos, "pk", antes, 40)
        mensajes = [public_turn(t) for t in reversed(filas)]
        if hilo_id is None:
            return Response(mensajes)
        return Response({"turnos": mensajes, "siguiente": siguiente})

    def post(self, request, hilo_id=None, lista=False):
        question = request.data.get("pregunta")
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 4000:
            return Response({"detail": "Escribe una pregunta de hasta 4000 caracteres."}, status=400)
        try:
            request_id = UUID(str(request.data.get("solicitud")))
        except ValueError:
            return Response({"detail": "La solicitud no es válida."}, status=400)
        question = question.strip()
        propios = HiloAsistente.objects.filter(usuario_id=request.user.id)
        try:
            with transaction.atomic():
                if hilo_id is None:
                    thread, _ = HiloAsistente.objects.get_or_create(
                        usuario_id=request.user.id, inicio=request_id if lista else None)
                    hilo_id = thread.pk
                thread = get_object_or_404(propios.select_for_update(nowait=True), pk=hilo_id)
                existing = thread.turnos.filter(solicitud=request_id).first()
                if existing:
                    if existing.pregunta != question:
                        return Response({"detail": "Esta solicitud ya se utilizó."}, status=409)
                    return Response({**public_turn(existing), "hilo": thread.pk})
                ultimos = thread.turnos.order_by("-pk")
                last = ultimos.first()
                agente = agent_reference()
                previous = last.respuesta_remota if last and last.agente == agente else None
                herramientas = HerramientasPortal(request)
                response_id, answer, sources = ask_foundry(
                    question, previous, herramientas, contexto_pagina(request.data.get("pagina")),
                    ultimos.values_list("pregunta", "respuesta")[:20],
                )
                herramientas.completar_botones_recomendados(answer)
                turn = thread.turnos.create(solicitud=request_id, pregunta=question, respuesta=answer,
                                            fuentes=sources, respuesta_remota=response_id,
                                            agente=agente, acciones=herramientas.acciones)
        except FoundryUnavailable as exc:
            logger.warning("Asistente Foundry no disponible (%s)", exc)
            return Response({"detail": "El asistente no está disponible. Puedes volver a enviar tu pregunta."}, status=503)
        except OperationalError as exc:
            if getattr(exc.__cause__, "pgcode", None) != "55P03":
                raise
            return Response({"detail": "Ya tienes una respuesta en curso. Espera un momento."}, status=409)
        return Response({**public_turn(turn), "hilo": thread.pk}, status=201)


class HiloAsistenteView(AsistenteView):
    def patch(self, request, hilo_id):
        titulo = request.data.get("titulo")
        if not isinstance(titulo, str):
            raise ValidationError({"titulo": "Escribe un nombre para la conversación."})
        titulo = " ".join(titulo.split())
        if not 1 <= len(titulo) <= 85:
            raise ValidationError({"titulo": "El nombre debe tener entre 1 y 85 caracteres."})
        with transaction.atomic():
            hilo = get_object_or_404(HiloAsistente.objects.select_for_update(), pk=hilo_id, usuario_id=request.user.id)
            hilo.titulo = titulo
            hilo.save(update_fields=["titulo"])
        return Response({"id": hilo.pk, "titulo": titulo})

    @transaction.atomic
    def delete(self, request, hilo_id):
        hilo = get_object_or_404(HiloAsistente.objects.select_for_update(), pk=hilo_id, usuario_id=request.user.id)
        hilo.delete()
        return Response(status=204)
