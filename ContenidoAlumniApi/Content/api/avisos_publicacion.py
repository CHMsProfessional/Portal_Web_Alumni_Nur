import json
from copy import copy

from rest_framework import serializers, status
from rest_framework.response import Response

from Content.models import Curso
from Content.services import notificar_publicacion, validate_carrera_ids


class CarrerasField(serializers.ListField):
    def get_value(self, data):
        if hasattr(data, "getlist") and self.field_name in data:
            values = data.getlist(self.field_name)
            if len(values) == 1 and values[0].lstrip().startswith("["):
                try:
                    return json.loads(values[0])
                except ValueError:
                    self.fail("not_a_list", input_type="texto")
            return values
        return super().get_value(data)


class PublicacionSerializer(serializers.ModelSerializer):
    carreras = CarrerasField(child=serializers.IntegerField(min_value=1), required=False)

    def validate_carreras(self, ids):
        carreras = list(dict.fromkeys(ids))
        if validate_carrera_ids(carreras, request=self.context.get("request")):
            raise serializers.ValidationError("No se pudieron validar las carreras seleccionadas.")
        return carreras

    def validate(self, attrs):
        attrs = super().validate(attrs)
        muestra = copy(self.instance) if self.instance else self.Meta.model()
        for campo, valor in attrs.items():
            setattr(muestra, campo, valor)
        if isinstance(muestra, Curso):
            vigente = muestra.inscripcion_abierta
        else:
            vigente = muestra.esta_vigente() and (not muestra.comunidad_id or muestra.comunidad.activo)
        if "notify_registered" in self.initial_data:
            self.enviar_aviso = serializers.BooleanField().run_validation(self.initial_data["notify_registered"])
        else:
            self.enviar_aviso = self.instance is None and bool(muestra.carreras) and vigente
        if self.enviar_aviso and not muestra.carreras:
            raise serializers.ValidationError({"carreras": "Selecciona al menos una carrera para enviar el aviso."})
        if self.enviar_aviso and not vigente:
            raise serializers.ValidationError({"notify_registered": "Solo se puede avisar de una publicación vigente."})
        return attrs


class PublicacionViewMixin:
    def create(self, request, *args, **kwargs):
        return self._guardar(request, None, False)

    def update(self, request, *args, **kwargs):
        return self._guardar(request, self.get_object(), kwargs.get("partial", False))

    def _guardar(self, request, instance, partial):
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        if instance is None:
            self.perform_create(serializer)
        else:
            self.perform_update(serializer)
        data = serializer.data
        if serializer.enviar_aviso:
            obj = serializer.instance
            curso = isinstance(obj, Curso)
            data["notificacion"] = notificar_publicacion(
                request, tipo="curso" if curso else "noticia", titulo=obj.titulo,
                contenido=obj.descripcion if curso else obj.contenido,
                fecha=obj.fecha_inicio if curso else obj.fecha_publicacion,
                carrera_ids=obj.carreras,
                alumni_ids=obj.comunidad.usuarios if not curso and obj.comunidad_id else None,
            )
        return Response(data, status=status.HTTP_201_CREATED if instance is None else status.HTTP_200_OK,
                        headers=self.get_success_headers(data) if instance is None else None)
