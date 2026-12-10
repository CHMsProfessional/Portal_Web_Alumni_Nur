from Content.services.form_data import mutable_payload
import json

from django.core.cache import cache
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import request, serializers, viewsets, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response

from Content.models import Comunidad, ConversacionComunidad
from Content.api.noticia_viewset import NoticiaSerializer
from Content.api.conversacion_comunidad_viewset import ConversacionComunidadSerializer
from Content.auth import JWTAuthentication
from Content.permissions.Allowed import Allowed
from Content.permissions.is_admin import isAdmin
from Content.permissions.permission_mixin import PermissionPolicyMixin
from Content.services import (
    validate_carrera_ids,
    validate_user_ids,
    get_users_batch,
    clear_user_profile_cache,
    clear_comunidad_members_cache,
    cache_key_comunidad_miembros,
    get_carreras_batch,
)


def _normalizar_ids(value, field_name: str):
    if value is None:
        return []

    if isinstance(value, list):
        ids = value
    elif isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            raise serializers.ValidationError(
                {field_name: [f"El campo '{field_name}' debe ser una lista JSON válida."]}
            )
        if not isinstance(parsed, list):
            raise serializers.ValidationError(
                {field_name: [f"El campo '{field_name}' debe ser una lista."]}
            )
        ids = parsed
    else:
        raise serializers.ValidationError(
            {field_name: [f"El campo '{field_name}' debe ser una lista."]}
        )

    normalizados = []
    for item in ids:
        try:
            normalizados.append(int(item))
        except (TypeError, ValueError):
            raise serializers.ValidationError(
                {field_name: [f"Todos los elementos de '{field_name}' deben ser IDs enteros válidos."]}
            )

    if len(normalizados) != len(set(normalizados)):
        raise serializers.ValidationError(
            {field_name: [f"La lista '{field_name}' contiene duplicados."]}
        )

    return normalizados


def _get_request_list(data, field_name: str):
    if hasattr(data, "getlist"):
        values = data.getlist(field_name)
        if values:
            return values

    return data.get(field_name)


class ComunidadSerializer(serializers.ModelSerializer):
    total_miembros = serializers.SerializerMethodField()
    total_conversaciones = serializers.SerializerMethodField()
    total_conversaciones_abiertas = serializers.SerializerMethodField()
    total_noticias_publicadas = serializers.SerializerMethodField()
    pertenece_usuario_actual = serializers.SerializerMethodField()
    puede_crear_conversacion = serializers.SerializerMethodField()
    puede_publicar_noticia = serializers.SerializerMethodField()

    class Meta:
        model = Comunidad
        fields = [
            "id",
            "nombre",
            "slug",
            "carreras",
            "usuarios",
            "imagen_portada",
            "fecha_creacion",
            "fecha_actualizacion",
            "descripcion",
            "activo",
            "total_miembros",
            "total_conversaciones",
            "total_conversaciones_abiertas",
            "total_noticias_publicadas",
            "pertenece_usuario_actual",
            "puede_crear_conversacion",
            "puede_publicar_noticia",
        ]
        read_only_fields = [
            "slug",
            "fecha_creacion",
            "fecha_actualizacion",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = getattr(self.context.get("request"), "user", None)
        if not getattr(user, "is_admin", False):
            data.pop("usuarios", None)
        return data

    def _get_request_user_id(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if not user or not getattr(user, "is_authenticated", False):
            return None

        user_id = getattr(user, "alumni_id", None)
        try:
            return int(user_id)
        except (TypeError, ValueError):
            return None

    def get_total_miembros(self, obj):
        return len(obj.usuarios or [])

    def get_total_conversaciones(self, obj):
        return obj.conversaciones.visibles_para(self.context["request"].user).filter(activa=True).count()

    def get_total_conversaciones_abiertas(self, obj):
        return obj.conversaciones.visibles_para(self.context["request"].user).filter(
            activa=True,
            estado=ConversacionComunidad.EstadoConversacion.ABIERTA
        ).count()

    def get_total_noticias_publicadas(self, obj):
        user = getattr(self.context.get("request"), "user", None)
        return obj.noticias.visibles_para(user).vigentes().count()

    def get_pertenece_usuario_actual(self, obj):
        user_id = self._get_request_user_id()
        if user_id is None:
            return False
        return obj.tiene_usuario(user_id)

    def get_puede_crear_conversacion(self, obj):
        user_id = self._get_request_user_id()
        if user_id is None:
            return False
        return obj.activo and obj.tiene_usuario(user_id)

    def get_puede_publicar_noticia(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        auth = getattr(request, "auth", None)

        if not user or not getattr(user, "is_authenticated", False):
            return False

        if isinstance(auth, dict):
            return bool(auth.get("is_admin", False))

        return bool(getattr(user, "is_admin", False))


@method_decorator(never_cache, name="dispatch")
class ComunidadViewSet(PermissionPolicyMixin, viewsets.ModelViewSet):
    queryset = Comunidad.objects.all().order_by("-fecha_creacion")
    serializer_class = ComunidadSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    authentication_classes = [JWTAuthentication]
    permission_classes_per_method = {
        "create": [isAdmin],
        "update": [isAdmin],
        "partial_update": [isAdmin],
        "destroy": [isAdmin],
        "list": [Allowed],
        "retrieve": [Allowed],
        "agregar_usuario": [Allowed],
        "quitar_usuario": [Allowed],
        "miembros_detalle": [Allowed],
        "get_comunidades_of_user": [Allowed],
        "hub": [Allowed],
        "conversaciones": [Allowed],
        "noticias": [Allowed],
        "carreras_detalle": [Allowed],
    }

    def get_authenticators(self):
        action = getattr(self, "action", None)
        auth_header = self.request.headers.get("Authorization")

        # Endpoints públicos con autenticación opcional:
        # si viene token, autenticamos; si no viene, se deja anónimo.
        if action in ["list", "retrieve", "hub", "noticias", "conversaciones"]:
            if auth_header:
                return [auth() for auth in self.authentication_classes]
            return []

        # En resolución temprana de DRF para GET sin action todavía definido
        if action is None and self.request.method == "GET":
            if auth_header:
                return [auth() for auth in self.authentication_classes]
            return []

        # Resto de endpoints: autenticación normal
        return [auth() for auth in self.authentication_classes]

    def get_queryset(self):
        queryset = Comunidad.objects.all()

        activo = self.request.query_params.get("activo")
        carrera = self.request.query_params.get("carrera")
        usuario = self.request.query_params.get("usuario")

        if activo is not None:
            activo_bool = activo.lower() in ["true", "1", "yes", "y"]
            queryset = queryset.filter(activo=activo_bool)

        if carrera and carrera.isdigit():
            queryset = queryset.filter(carreras__contains=[int(carrera)])

        if usuario and usuario.isdigit():
            if not getattr(self.request.user, "is_admin", False) and int(usuario) != getattr(self.request.user, "alumni_id", None):
                return queryset.none()
            queryset = queryset.filter(usuarios__contains=[int(usuario)])

        return queryset.order_by("-fecha_creacion")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["request"] = self.request
        return context

    def _parse_payload(self, request, partial=False):
        mutable_data = mutable_payload(request.data)
        carreras = []
        usuarios = []

        if "carreras" in request.data or not partial:
            carreras = _normalizar_ids(
                _get_request_list(request.data, "carreras"),
                "carreras"
            )

            if hasattr(mutable_data, "setlist"):
                mutable_data.setlist("carreras", [str(carrera_id) for carrera_id in carreras])
            else:
                mutable_data["carreras"] = carreras

        if "usuarios" in request.data or not partial:
            usuarios = _normalizar_ids(
                _get_request_list(request.data, "usuarios"),
                "usuarios"
            )

            if hasattr(mutable_data, "setlist"):
                mutable_data.setlist("usuarios", [str(usuario_id) for usuario_id in usuarios])
            else:
                mutable_data["usuarios"] = usuarios

        faltantes_carreras = validate_carrera_ids(carreras, request=request)
        if faltantes_carreras:
            raise serializers.ValidationError({
                "carreras": [f"IDs inválidos o no encontrados: {', '.join(map(str, faltantes_carreras))}"]
            })

        faltantes_usuarios = validate_user_ids(usuarios, request=request)
        if faltantes_usuarios:
            raise serializers.ValidationError({
                "usuarios": [f"IDs inválidos o no encontrados: {', '.join(map(str, faltantes_usuarios))}"]
            })

        return mutable_data

    def create(self, request, *args, **kwargs):
        mutable_data = self._parse_payload(request, partial=False)

        serializer = self.get_serializer(data=mutable_data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)

        comunidad = serializer.instance
        clear_comunidad_members_cache(comunidad.id)

        output = self.get_serializer(comunidad)
        return Response(output.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()

        mutable_data = self._parse_payload(request, partial=partial)

        serializer = self.get_serializer(instance, data=mutable_data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        clear_comunidad_members_cache(instance.id)

        output = self.get_serializer(serializer.instance)
        return Response(output.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def agregar_usuario(self, request, pk=None):
        comunidad = self.get_object()
        user_id = request.data.get("user_id")

        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return Response({"error": "El 'user_id' debe ser entero."}, status=status.HTTP_400_BAD_REQUEST)
        if not getattr(request.user, "is_admin", False) and user_id != getattr(request.user, "alumni_id", None):
            return Response({"detail": "Solo puedes gestionar tu propia membresía."}, status=status.HTTP_403_FORBIDDEN)


        faltantes = validate_user_ids([user_id], request=request)
        if faltantes:
            return Response({"error": "El usuario no existe en Access."}, status=status.HTTP_404_NOT_FOUND)

        usuarios = comunidad.usuarios or []
        if user_id in usuarios:
            return Response(
                {
                    "message": "El usuario ya pertenece a la comunidad.",
                    "comunidad": self.get_serializer(comunidad).data,
                },
                status=status.HTTP_200_OK,
            )

        comunidad.usuarios = usuarios + [user_id]
        comunidad.save(update_fields=["usuarios", "fecha_actualizacion"])

        clear_user_profile_cache(user_id)
        clear_comunidad_members_cache(comunidad.id)

        return Response(
            {
                "message": f"Usuario {user_id} agregado a la comunidad.",
                "comunidad": self.get_serializer(comunidad).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def quitar_usuario(self, request, pk=None):
        comunidad = self.get_object()
        user_id = request.data.get("user_id")

        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return Response({"error": "El 'user_id' debe ser entero."}, status=status.HTTP_400_BAD_REQUEST)
        if not getattr(request.user, "is_admin", False) and user_id != getattr(request.user, "alumni_id", None):
            return Response({"detail": "Solo puedes gestionar tu propia membresía."}, status=status.HTTP_403_FORBIDDEN)


        usuarios = comunidad.usuarios or []
        if user_id not in usuarios:
            return Response({"message": "El usuario no pertenece a la comunidad."}, status=status.HTTP_200_OK)

        comunidad.usuarios = [uid for uid in usuarios if uid != user_id]
        comunidad.save(update_fields=["usuarios", "fecha_actualizacion"])

        clear_user_profile_cache(user_id)
        clear_comunidad_members_cache(comunidad.id)

        return Response(
            {"message": f"Usuario {user_id} removido de la comunidad."},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"])
    def miembros_detalle(self, request, pk=None):
        comunidad = self.get_object()
        es_admin = getattr(request.user, "is_admin", False)
        if not es_admin and not comunidad.tiene_usuario(getattr(request.user, "alumni_id", None)):
            return Response({"detail": "Solo los miembros pueden consultar el directorio."}, status=status.HTTP_403_FORBIDDEN)
        ids = comunidad.usuarios or []
        if not ids:
            return Response({"usuarios": []})

        cache_key = cache_key_comunidad_miembros(comunidad.id)
        usuarios = None if es_admin else cache.get(cache_key)
        if usuarios is None:
            usuarios = get_users_batch(ids, request=request)
            if usuarios is None:
                return Response({"error": "No se pudo obtener miembros desde Access."}, status=status.HTTP_502_BAD_GATEWAY)
            if not es_admin:
                usuarios = [{
                    "id": perfil["id"],
                    "user": {key: perfil["user"].get(key) for key in ("id", "username", "first_name", "last_name")},
                    "carrera_nombre": perfil.get("carrera_nombre"),
                } for perfil in usuarios]
                cache.set(cache_key, usuarios, timeout=60)
        perfiles_actuales = set(ids)
        return Response({"usuarios": [perfil for perfil in usuarios if perfil["id"] in perfiles_actuales]})

    @action(detail=True, methods=["get"])
    def carreras_detalle(self, request, pk=None):
        comunidad = self.get_object()
        ids = comunidad.carreras or []

        if not ids:
            return Response({"carreras": []}, status=status.HTTP_200_OK)

        carreras = get_carreras_batch(ids, request=request)
        if carreras is None:
            return Response(
                {"error": "No se pudo obtener carreras desde Access."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({"carreras": carreras}, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="get-comunidades-of-user", url_name="get_comunidades_of_user")
    def get_comunidades_of_user(self, request):
        user_id = request.data.get("user_id")
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return Response({"detail": "El 'user_id' debe ser entero."}, status=status.HTTP_400_BAD_REQUEST)

        if not getattr(request.user, "is_admin", False) and user_id != getattr(request.user, "alumni_id", None):
            return Response({"detail": "Solo puedes consultar tus comunidades."}, status=status.HTTP_403_FORBIDDEN)

        comunidades = Comunidad.objects.filter(
            usuarios__contains=[user_id],
            activo=True
        ).order_by("-fecha_creacion")

        serializer = self.get_serializer(comunidades, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def conversaciones(self, request, pk=None):
        comunidad = self.get_object()

        queryset = comunidad.conversaciones.select_related("comunidad").visibles_para(request.user).filter(activa=True)

        estado = request.query_params.get("estado")
        if estado in [
            ConversacionComunidad.EstadoConversacion.ABIERTA,
            ConversacionComunidad.EstadoConversacion.CERRADA,
        ]:
            queryset = queryset.filter(estado=estado)

        data = ConversacionComunidadSerializer(queryset.order_by("-ultimo_mensaje_at", "-fecha_creacion"),
                                               many=True, context=self.get_serializer_context()).data
        return Response({"conversaciones": data}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def noticias(self, request, pk=None):
        comunidad = self.get_object()

        queryset = (comunidad.noticias.select_related("comunidad", "evento")
                    .visibles_para(request.user).filtradas(request.query_params))
        data = NoticiaSerializer(queryset, many=True, context=self.get_serializer_context()).data
        return Response({"noticias": data}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def hub(self, request, pk=None):

        comunidad = self.get_object()
        comunidad_data = self.get_serializer(comunidad).data

        conversaciones_qs = comunidad.conversaciones.select_related("comunidad").visibles_para(request.user).filter(activa=True).order_by(
            "-ultimo_mensaje_at",
            "-fecha_creacion"
        )[:10]

        noticias_qs = (comunidad.noticias.select_related("comunidad", "evento")
                       .visibles_para(request.user).vigentes()[:10])

        conversaciones = ConversacionComunidadSerializer(conversaciones_qs, many=True, context=self.get_serializer_context()).data
        noticias = NoticiaSerializer(noticias_qs, many=True, context=self.get_serializer_context()).data

        return Response(
            {
                "comunidad": comunidad_data,
                "conversaciones": conversaciones,
                "noticias": noticias,
            },
            status=status.HTTP_200_OK,
        )