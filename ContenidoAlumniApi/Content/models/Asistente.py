from django.db import models


class HiloAsistente(models.Model):
    usuario_id = models.PositiveIntegerField(db_index=True)
    inicio = models.UUIDField(null=True, blank=True)
    titulo = models.CharField(max_length=85, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario_id"], condition=models.Q(inicio__isnull=True),
                                    name="asistente_hilo_original_unico"),
            models.UniqueConstraint(fields=["usuario_id", "inicio"], name="asistente_inicio_unico"),
        ]


class TurnoAsistente(models.Model):
    hilo = models.ForeignKey(HiloAsistente, related_name="turnos", on_delete=models.CASCADE)
    solicitud = models.UUIDField()
    pregunta = models.TextField()
    respuesta = models.TextField()
    fuentes = models.JSONField(default=list)
    acciones = models.JSONField(default=list)
    agente = models.CharField(max_length=255, default="")
    respuesta_remota = models.CharField(max_length=255)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hilo", "solicitud"], name="turno_asistente_solicitud_unica"),
        ]
