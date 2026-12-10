from Content.views.media import ChatAttachmentSerializerMixin
from django.db import transaction
from django.utils import timezone
from Content.services.chat_events import publish_after_commit
from rest_framework import serializers, viewsets, status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response

from Content.models import MensajeConversacion, ConversacionComunidad
from Content.auth import JWTAuthentication
from Content.permissions.Allowed import Allowed
from rest_framework.permissions import IsAuthenticated
from Content.permissions.permission_mixin import PermissionPolicyMixin


class MensajeConversacionSerializer(ChatAttachmentSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = MensajeConversacion
        fields = [
            "id",
            "conversacion",
            "autor_id",
            "contenido",
            "archivo",
            "imagen",
            "estado",
            "fecha_envio",
            "fecha_actualizacion",
            "editado",
        ]
        read_only_fields = [
            "autor_id",
            "estado",
            "fecha_envio",
            "fecha_actualizacion",
            "editado",
        ]

    def _get_request_user_id(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        user_id = getattr(user, "id", None)
        try:
            return int(user_id)
        except (TypeError, ValueError):
            return None

    def validate_conversacion(self, value):
        if not value.activa:
            raise serializers.ValidationError("No se puede enviar mensajes a una conversación inactiva.")
        return value

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        conversacion = attrs.get("conversacion", getattr(instance, "conversacion", None))
        contenido = (attrs.get("contenido", getattr(instance, "contenido", "")) or "").strip()
        archivo = attrs.get("archivo", getattr(instance, "archivo", None))
        imagen = attrs.get("imagen", getattr(instance, "imagen", None))

        if not contenido and not archivo and not imagen:
            raise serializers.ValidationError(
                "Debe enviar contenido, un archivo o una imagen."
            )

        if conversacion is None:
            raise serializers.ValidationError({
                "conversacion": "La conversación es obligatoria."
            })

        user_id = self._get_request_user_id()

        if instance is not None and conversacion.pk != instance.conversacion_id:
            raise serializers.ValidationError("El mensaje pertenece a otra conversación.")
        if not conversacion.comunidad.activo:
            raise serializers.ValidationError("La comunidad está inactiva.")
        if instance is None:
            if user_id is None:
                raise serializers.ValidationError("No se pudo determinar el usuario autenticado.")

            if not conversacion.comunidad.tiene_usuario(getattr(self.context["request"].user, "alumni_id", None)):
                raise serializers.ValidationError({
                    "conversacion": "Solo los miembros de la comunidad pueden enviar mensajes."
                })

            if not conversacion.esta_abierta():
                raise serializers.ValidationError({
                    "conversacion": "La conversación está cerrada y no admite nuevos mensajes."
                })

        else:
            if user_id != instance.autor_id:
                raise serializers.ValidationError(
                    "No tienes permisos para modificar este mensaje."
                )

        return attrs


class MensajeConversacionViewSet(PermissionPolicyMixin, viewsets.ModelViewSet):
    queryset = MensajeConversacion.objects.select_related(
        "conversacion",
        "conversacion__comunidad",
    ).all()
    serializer_class = MensajeConversacionSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    authentication_classes = [JWTAuthentication]
    permission_classes_per_method = {
        "create": [Allowed],
        "update": [IsAuthenticated],
        "partial_update": [IsAuthenticated],
        "destroy": [IsAuthenticated],
        "list": [Allowed],
        "retrieve": [Allowed],
    }

    def get_queryset(self):
        queryset = super().get_queryset().filter(estado=MensajeConversacion.EstadoMensaje.ACTIVO)
        if not self._is_admin():
            user_id = getattr(self.request.user, "alumni_id", None)
            if not user_id:
                return queryset.none()
            queryset = queryset.filter(conversacion__comunidad__usuarios__contains=[user_id])
        if self.action in ("update", "partial_update", "destroy"):
            queryset = queryset.select_for_update(of=("self",))
        room = self.request.query_params.get("conversacion")
        if room:
            if not room.isdigit():
                return queryset.none()
            queryset = queryset.filter(conversacion_id=int(room))
        return queryset.order_by("fecha_envio", "pk")

    def publish(self, mensaje):
        payload = MensajeConversacionSerializer(mensaje).data
        if mensaje.estado == MensajeConversacion.EstadoMensaje.ELIMINADO:
            payload = {"id": mensaje.pk, "estado": mensaje.estado}
        publish_after_commit(f"conversacion_{mensaje.conversacion_id}", {"type": "chat.message", "mensaje": dict(payload)})

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def _request_user_id(self):
        user_id = getattr(self.request.user, "id", None)
        try:
            return int(user_id)
        except (TypeError, ValueError):
            return None

    def _is_admin(self):
        user = getattr(self.request, "user", None)
        auth = getattr(self.request, "auth", None)

        if user and getattr(user, "is_authenticated", False) and getattr(user, "is_admin", False):
            return True

        if isinstance(auth, dict):
            return bool(auth.get("is_admin", False))

        return False

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        room = ConversacionComunidad.objects.select_for_update().get(pk=serializer.validated_data["conversacion"].pk)
        if not room.esta_abierta():
            raise serializers.ValidationError("La conversación está cerrada.")
        mensaje = serializer.save(autor_id=self._request_user_id(), conversacion=room)

        conversacion = mensaje.conversacion
        conversacion.ultimo_mensaje_at = mensaje.fecha_envio
        conversacion.save(update_fields=["ultimo_mensaje_at", "fecha_actualizacion"])

        self.publish(mensaje)
        output = self.get_serializer(mensaje)
        return Response(output.data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()

        if self._request_user_id() != instance.autor_id:
            return Response(
                {"detail": "No tienes permisos para modificar este mensaje."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)

        mensaje = serializer.save(
            editado=True,
            fecha_actualizacion=timezone.now(),
        )

        self.publish(mensaje)
        output = self.get_serializer(mensaje)
        return Response(output.data, status=status.HTTP_200_OK)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        if self._request_user_id() != instance.conversacion.creador_id:
            return Response(
                {"detail": "Solo quien creó la conversación puede eliminar sus mensajes."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance.contenido = ""
        instance.archivo = None
        instance.imagen = None
        instance.estado = MensajeConversacion.EstadoMensaje.ELIMINADO
        instance.editado = True
        instance.fecha_actualizacion = timezone.now()
        instance.save(update_fields=["contenido", "archivo", "imagen", "estado", "editado", "fecha_actualizacion"])

        self.publish(instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data, status=status.HTTP_200_OK)