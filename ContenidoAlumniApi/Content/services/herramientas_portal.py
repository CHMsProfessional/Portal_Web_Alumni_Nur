"""Herramientas de lectura y navegación disponibles en el portal autenticado."""
import re
import unicodedata
from functools import cached_property, reduce
from operator import or_

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Q, Value
from django.utils.html import strip_tags

from Content.models import Comunidad, Curso, Noticia
from Content.services import get_authenticated_user


SECCIONES = {
    "inicio": "Inicio", "perfil": "Mi perfil", "editar_perfil": "Editar mi perfil",
    "mis_cursos": "Mis cursos", "catalogo": "Cursos disponibles", "comunidades": "Comunidades",
    "noticias": "Noticias", "eventos": "Eventos", "documentos": "Repositorio", "servicios": "Servicios",
}
PAGE_SIZE = 6


def contexto_pagina(path):
    if not isinstance(path, str) or len(path) > 120:
        return "Portal Alumni"
    if path == "/":
        return "Inicio"
    sections = {"perfil/editar": "Editar mi perfil", "perfil": "Mi perfil", "cursos": "Mis cursos",
                "cursos/lista": "Cursos disponibles", "comunidad": "Comunidades", "noticias": "Noticias",
                "eventos": "Eventos", "repositorio": "Repositorio", "servicios": "Servicios"}
    if path.strip("/") in sections:
        return sections[path.strip("/")]
    for pattern, title in [(r"/noticias/\d+", "Lectura de noticia"), (r"/cursos/detalle/\d+", "Ficha de curso"),
                           (r"/comunidad/\d+(?:/hub)?", "Página de comunidad"),
                           (r"/comunidad/\d+/conversaciones", "Conversaciones de comunidad"),
                           (r"/comunidad/(?:\d+/conversaciones/\d+|chat/\d+)", "Chat de comunidad")]:
        if re.fullmatch(pattern, path):
            return title
    return "Portal Alumni"


def texto_publico(texto, limite=500):
    return " ".join(strip_tags((texto or "")[:6000]).split())[:limite]


def ficha_curso(curso):
    return {"titulo": curso.titulo, "descripcion": texto_publico(curso.descripcion),
            "modalidad": curso.get_modalidad_display(), "responsable": curso.responsable,
            "inicio": curso.fecha_inicio.isoformat(), "fin": curso.fecha_fin.isoformat() if curso.fecha_fin else None,
            "estado": curso.get_estado_display(), "inscripcion_abierta": curso.inscripcion_abierta}


def afinidad(texto, vector):
    palabras = list(dict.fromkeys(re.findall(r"[^\W_]+", texto.lower())))[:28]
    consultas = [SearchQuery(p, config="spanish") for p in palabras if len(p) > 1]
    return SearchRank(vector, reduce(or_, consultas)) if consultas else Value(0.0)


class HerramientasPortal:
    def __init__(self, request):
        self.request = request
        self.acciones = []
        self.candidatos = {}

    @cached_property
    def perfil(self):
        data, code = get_authenticated_user(self.request)
        if (code != 200 or not isinstance(data, dict) or not data.get("id")
                or (data.get("user") or {}).get("id") != self.request.user.id):
            return None
        return data

    def boton(self, destino, etiqueta, pk=None):
        action = {"destino": destino, "etiqueta": etiqueta}
        if pk is not None:
            action["id"] = pk
        if action not in self.acciones and len(self.acciones) < 24:
            self.acciones.append(action)

    def pagina_actual(self):
        path = self.request.data.get("pagina")
        seccion = contexto_pagina(path)
        resultado = {"seccion": seccion}
        if not isinstance(path, str) or seccion == "Portal Alumni":
            return resultado
        if seccion == "Ficha de curso":
            curso = Curso.objects.filter(pk=int(path.split("/")[-1])).first()
            if curso:
                return {**resultado, "curso": ficha_curso(curso)}
        elif seccion == "Lectura de noticia":
            nota = Noticia.objects.visibles_para(self.request.user).vigentes().filter(pk=int(path.split("/")[-1])).first()
            if nota:
                return {**resultado, "titulo": nota.titulo, "resumen": texto_publico(nota.resumen or nota.contenido, 1200)}
        elif seccion == "Página de comunidad":
            grupo = Comunidad.objects.filter(pk=int(path.split("/")[2]), activo=True).first()
            if grupo:
                return {**resultado, "nombre": grupo.nombre, "descripcion": texto_publico(grupo.descripcion)}
        else:
            return resultado
        return {**resultado, "error": "La ficha no está disponible."}

    def cursos(self, args):
        if (not {"texto", "inscripcion"} <= args.keys() or args.keys() - {"texto", "inscripcion", "pagina", "disponibles"}
                or not isinstance(args["texto"], str) or len(args["texto"]) > 140
                or type(args["inscripcion"]) is not bool or type(args.get("disponibles", False)) is not bool):
            return {"error": "Búsqueda inválida."}
        pagina = args.get("pagina", 1)
        if type(pagina) is not int or not 1 <= pagina <= 10000:
            return {"error": "Página inválida."}
        personales = args.get("disponibles") or args["inscripcion"]
        if personales and self.perfil is None:
            return {"error": "No se pudo verificar tu disponibilidad."}
        qs = Curso.abiertos() if personales else Curso.objects.all()
        if args.get("disponibles"):
            qs = qs.exclude(inscritos__contains=[self.perfil["id"]])
        texto = args["texto"].strip()
        if texto:
            qs = qs.filter(Q(titulo__icontains=texto) | Q(descripcion__icontains=texto))
        qs = qs.order_by("fecha_inicio", "pk")
        offset = (pagina - 1) * PAGE_SIZE
        resultados = []
        for curso in qs[offset:offset + PAGE_SIZE]:
            preparar = bool(args["inscripcion"] and texto and self.perfil["id"] not in curso.inscritos)
            self.boton("inscripcion" if preparar else "curso",
                       f"Revisar inscripción · {curso.titulo}" if preparar else curso.titulo, curso.pk)
            resultados.append({**ficha_curso(curso), "preparar_inscripcion": preparar})
        return {"resultados": resultados, "total": qs.count(), "pagina": pagina}

    def recomendar(self, intereses):
        if not isinstance(intereses, str) or len(intereses) > 200:
            return {"error": "Intereses inválidos."}
        if self.perfil is None:
            return {"error": "No se pudo verificar tu perfil para recomendar cursos."}
        perfil_id = self.perfil["id"]
        carrera = self.perfil.get("carrera_nombre") or ""
        grupos = list(Comunidad.objects.filter(activo=True, usuarios__contains=[perfil_id])
                      .order_by("-pk").values_list("nombre", flat=True)[:8])
        cursados = list(Curso.objects.filter(inscritos__contains=[perfil_id])
                        .order_by("-fecha_inicio", "-pk").values_list("titulo", flat=True)[:8])
        vector = SearchVector("titulo", config="spanish", weight="A") + SearchVector("descripcion", config="spanish", weight="B")
        qs = Curso.abiertos().exclude(inscritos__contains=[perfil_id]).annotate(
            preferencias=afinidad(intereses, vector), academica=afinidad(" ".join([carrera, *cursados, *grupos]), vector)
        ).order_by("-preferencias", "-academica", "fecha_inicio", "pk")
        self.candidatos = {i: c for i, c in enumerate(qs[:10], 1)}
        return {"carrera": carrera, "comunidades": grupos, "inscripciones_previas": cursados,
                "opciones": [{"opcion": i, **ficha_curso(c)} for i, c in self.candidatos.items()]}

    def ofrecer(self, opciones):
        if (not isinstance(opciones, list) or not 1 <= len(opciones) <= 3
                or any(type(i) is not int or i not in self.candidatos for i in opciones)):
            return {"error": "Selecciona de una a tres opciones de la consulta actual."}
        cursos = [self.candidatos[i] for i in dict.fromkeys(opciones)]
        vigentes = set(Curso.abiertos().exclude(inscritos__contains=[self.perfil["id"]])
                       .filter(pk__in=[c.pk for c in cursos]).values_list("pk", flat=True))
        for c in cursos:
            if c.pk in vigentes:
                self.boton("curso", c.titulo, c.pk)
        return {"cursos_ofrecidos": [c.titulo for c in cursos if c.pk in vigentes]}

    def completar_botones_recomendados(self, respuesta):
        if not self.candidatos:
            return

        def normalizar(texto):
            plano = unicodedata.normalize("NFKD", texto.casefold())
            return " ".join(re.findall(r"[^\W_]+", "".join(c for c in plano if not unicodedata.combining(c))))

        texto = " " + normalizar(respuesta) + " "
        mencionados = []
        for i, curso in self.candidatos.items():
            titulo = normalizar(curso.titulo)
            posicion = texto.find(" " + titulo + " ")
            if titulo and posicion >= 0:
                mencionados.append((posicion, i))
        if mencionados:
            opciones = [i for _, i in sorted(mencionados)[:3]]
            self.ofrecer(opciones)

    def ejecutar(self, nombre, args):
        if not isinstance(args, dict):
            return {"error": "Argumentos inválidos."}
        if nombre == "abrir_seccion" and set(args) == {"seccion"}:
            seccion = args["seccion"]
            if isinstance(seccion, str) and seccion in SECCIONES:
                self.boton(seccion, SECCIONES[seccion])
                return {"seccion": SECCIONES[seccion]}
        if nombre == "mi_perfil" and not args:
            if self.perfil is None:
                return {"error": "No se pudo consultar el perfil actual."}
            user = self.perfil["user"]
            nombre = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])).strip()
            self.boton("perfil", "Mi perfil")
            return {"nombre": nombre or None, "carrera": self.perfil.get("carrera_nombre") or None}
        if nombre == "mis_inscripciones" and set(args) == {"tipo", "pagina"}:
            tipo, pagina = args["tipo"], args["pagina"]
            if tipo not in ("cursos", "comunidades") or type(pagina) is not int or not 1 <= pagina <= 10000:
                return {"error": "Tipo o página inválidos."}
            if self.perfil is None:
                return {"error": "No se pudieron verificar tus inscripciones."}
            perfil_id = self.perfil["id"]
            if tipo == "cursos":
                qs = Curso.objects.filter(inscritos__contains=[perfil_id]).order_by("titulo", "pk")
                rows = qs.values_list("pk", "titulo")
                destino = "curso"
            else:
                qs = Comunidad.objects.filter(usuarios__contains=[perfil_id]).order_by("nombre", "pk")
                rows = qs.values_list("pk", "nombre")
                destino = "comunidad"
            offset = (pagina - 1) * PAGE_SIZE
            nombres = []
            for pk, titulo in rows[offset:offset + PAGE_SIZE]:
                nombres.append(titulo)
                self.boton(destino, titulo, pk)
            return {"tipo": tipo, "pagina": pagina, "total": qs.count(), "resultados": nombres}
        if nombre == "pagina_actual" and not args:
            return self.pagina_actual()
        if nombre == "buscar_cursos":
            return self.cursos(args)
        if nombre == "recomendar_cursos" and set(args) == {"intereses"}:
            return self.recomendar(args["intereses"])
        if nombre == "ofrecer_cursos" and set(args) == {"opciones"}:
            return self.ofrecer(args["opciones"])
        if nombre == "buscar_noticias" and set(args) == {"texto"}:
            texto = args["texto"]
            if not isinstance(texto, str) or len(texto) > 140:
                return {"error": "Búsqueda inválida."}
            qs = Noticia.objects.visibles_para(self.request.user).vigentes().filter(titulo__icontains=texto.strip())
            rows = list(qs.order_by("-fecha_publicacion", "pk").values_list("pk", "titulo")[:PAGE_SIZE])
            for pk, titulo in rows:
                self.boton("noticia", titulo, pk)
            return {"resultados": [titulo for _, titulo in rows]}
        return {"error": "La herramienta o sus argumentos no están disponibles."}
