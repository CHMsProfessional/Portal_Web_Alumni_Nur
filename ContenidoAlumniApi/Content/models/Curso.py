from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone


class Curso(models.Model):
    class Modalidad(models.TextChoices):
        PRESENCIAL = 'PRESENCIAL', 'Presencial'
        VIRTUAL = 'VIRTUAL', 'Virtual'
        MIXTO = 'MIXTO', 'Mixto'

    class Estado(models.TextChoices):
        ACTIVO = 'ACTIVO', 'Activo'
        INACTIVO = 'INACTIVO', 'Inactivo'
        FINALIZADO = 'FINALIZADO', 'Finalizado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    carreras = ArrayField(models.PositiveIntegerField(), blank=True, default=list)
    titulo = models.CharField(max_length=255)
    descripcion = models.TextField(blank=True, null=True, help_text="Descripción del curso")
    responsable = models.CharField(max_length=255, help_text="Nombre del encargado del curso (docente o responsable)")

    modalidad = models.CharField(max_length=20, choices=Modalidad.choices, default=Modalidad.PRESENCIAL)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.ACTIVO)

    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(blank=True, null=True, help_text="Fecha de finalización del curso (opcional)")

    inscritos = ArrayField(models.IntegerField(), blank=True, default=list)

    imagen_portada = models.ImageField(upload_to='cursos/portadas/', null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    @classmethod
    def abiertos(cls):
        return cls.objects.filter(estado=cls.Estado.ACTIVO).filter(
            models.Q(fecha_fin__isnull=True) | models.Q(fecha_fin__gte=timezone.localdate())
        )

    @property
    def inscripcion_abierta(self):
        return self.estado == self.Estado.ACTIVO and (self.fecha_fin is None or self.fecha_fin >= timezone.localdate())

    def __str__(self):
        return f"{self.titulo} ({self.get_estado_display()})"

    class Meta:
        ordering = ['-fecha_creacion']
