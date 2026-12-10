from Content.api.avisos_publicacion import PublicacionSerializer, PublicacionViewMixin
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers, viewsets

from Content.models import Noticia
from Content.auth import JWTAuthentication
from Content.permissions.Allowed import Allowed
from Content.permissions.is_admin import isAdmin
from Content.permissions.permission_mixin import PermissionPolicyMixin


class NoticiaSerializer(PublicacionSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    destino_display = serializers.CharField(source="get_destino_display", read_only=True)
    comunidad_nombre = serializers.CharField(source="comunidad.nombre", read_only=True)
    evento_titulo = serializers.CharField(source="evento.titulo", read_only=True)

    class Meta:
        model = Noticia
        fields = [
            "id",
            "titulo", "carreras",
            "resumen",
            "contenido",
            "imagen",
            "tipo",
            "tipo_display",
            "destino",
            "destino_display",
            "comunidad",
            "comunidad_nombre",
            "evento",
            "evento_titulo",
            "boton_texto",
            "boton_url",
            "publicado",
            "destacado",
            "orden",
            "fecha_publicacion",
            "fecha_actualizacion",
            "fecha_inicio_publicacion",
            "fecha_fin_publicacion",
            "creado_por_id",
            "actualizado_por_id",
        ]
        read_only_fields = [
            "fecha_publicacion",
            "fecha_actualizacion",
            "creado_por_id",
            "actualizado_por_id",
        ]

    def get_fields(self):
        fields = super().get_fields()
        user = getattr(self.context.get("request"), "user", None)
        if not getattr(user, "is_admin", False):
            for field in ("orden", "fecha_inicio_publicacion", "fecha_fin_publicacion",
                          "creado_por_id", "actualizado_por_id"):
                fields.pop(field, None)
        return fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get("imagen") and not (instance.es_publicable_en_home() and instance.esta_vigente()):
            data["imagen"] += "?privada=1"
        return data

    def validate_tipo(self, value):
        tipos_validos = [choice[0] for choice in Noticia.TipoNoticia.choices]
        if value not in tipos_validos:
            raise serializers.ValidationError(
                f"Tipo inválido. Debe ser uno de: {', '.join(tipos_validos)}"
            )
        return value

    def validate_destino(self, value):
        destinos_validos = [choice[0] for choice in Noticia.DestinoNoticia.choices]
        if value not in destinos_validos:
            raise serializers.ValidationError(
                f"Destino inválido. Debe ser uno de: {', '.join(destinos_validos)}"
            )
        return value

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        tipo = attrs.get("tipo", getattr(instance, "tipo", Noticia.TipoNoticia.NORMAL))
        destino = attrs.get("destino", getattr(instance, "destino", Noticia.DestinoNoticia.HOME))
        comunidad = attrs.get("comunidad", getattr(instance, "comunidad", None))
        evento = attrs.get("evento", getattr(instance, "evento", None))
        boton_texto = (attrs.get("boton_texto", getattr(instance, "boton_texto", "")) or "").strip()
        boton_url = (attrs.get("boton_url", getattr(instance, "boton_url", "")) or "").strip()
        fecha_inicio = attrs.get(
            "fecha_inicio_publicacion",
            getattr(instance, "fecha_inicio_publicacion", None)
        )
        fecha_fin = attrs.get(
            "fecha_fin_publicacion",
            getattr(instance, "fecha_fin_publicacion", None)
        )

        if destino == Noticia.DestinoNoticia.HOME and comunidad is not None:
            raise serializers.ValidationError({
                "comunidad": "Las noticias con destino HOME no deben estar vinculadas a una comunidad."
            })

        if destino == Noticia.DestinoNoticia.COMUNIDAD and comunidad is None:
            raise serializers.ValidationError({
                "comunidad": "Las noticias con destino COMUNIDAD requieren una comunidad."
            })

        requiere_boton = tipo in {
            Noticia.TipoNoticia.BOTON,
            Noticia.TipoNoticia.BOTON_EVENTO,
        }
        requiere_evento = tipo in {
            Noticia.TipoNoticia.EVENTO,
            Noticia.TipoNoticia.BOTON_EVENTO,
        }

        if requiere_boton:
            if not boton_texto:
                raise serializers.ValidationError({
                    "boton_texto": "Este tipo de noticia requiere texto para el botón."
                })
            if not boton_url:
                raise serializers.ValidationError({
                    "boton_url": "Este tipo de noticia requiere URL para el botón."
                })
        else:
            if boton_texto:
                raise serializers.ValidationError({
                    "boton_texto": "Este tipo de noticia no admite botón."
                })
            if boton_url:
                raise serializers.ValidationError({
                    "boton_url": "Este tipo de noticia no admite URL de botón."
                })

        if requiere_evento and evento is None:
            raise serializers.ValidationError({
                "evento": "Este tipo de noticia requiere un evento relacionado."
            })

        if not requiere_evento and evento is not None:
            raise serializers.ValidationError({
                "evento": "Este tipo de noticia no admite evento relacionado."
            })

        if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
            raise serializers.ValidationError({
                "fecha_fin_publicacion": "La fecha fin no puede ser menor que la fecha inicio."
            })

        return super().validate(attrs)


@method_decorator(never_cache, name="dispatch")
class NoticiaViewSet(PublicacionViewMixin, PermissionPolicyMixin, viewsets.ModelViewSet):
    queryset = Noticia.objects.all().order_by("-destacado", "orden", "-fecha_publicacion")
    serializer_class = NoticiaSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes_per_method = {
        "create": [isAdmin],
        "update": [isAdmin],
        "partial_update": [isAdmin],
        "destroy": [isAdmin],
        "list": [Allowed],
        "retrieve": [Allowed],
    }

    def get_queryset(self):
        return (Noticia.objects.select_related("comunidad", "evento")
                .visibles_para(self.request.user).filtradas(self.request.query_params))

    def perform_create(self, serializer):
        uid = getattr(self.request.user, "id", None)
        serializer.save(creado_por_id=uid, actualizado_por_id=uid)

    def perform_update(self, serializer):
        serializer.save(actualizado_por_id=getattr(self.request.user, "id", None))
