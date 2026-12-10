import posixpath
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import Http404
from django.views.decorators.cache import never_cache
from django.views.static import serve
from rest_framework.decorators import api_view, authentication_classes, permission_classes

from Content.auth import JWTAuthentication
from Content.models import ConversacionComunidad, MensajeComunidad, MensajeConversacion, Noticia
from Content.permissions.Allowed import Allowed


CHAT_FOLDERS = {"mensajes_archivos", "mensajes_imagenes", "mensajes_conversacion"}
SALT = "alumni.chat.attachment"


def attachment_url(message, field):
    attachment = getattr(message, field)
    if not attachment:
        return None
    signature = signing.dumps([message._meta.model_name, message.pk, field, attachment.name], salt=SALT)
    return attachment.url + "?" + urlencode({"firma": signature})


class ChatAttachmentSerializerMixin:
    def to_representation(self, instance):
        data = super().to_representation(instance)
        for field in ("imagen", "archivo"):
            data[field] = attachment_url(instance, field)
        return data


@never_cache
@api_view(["GET", "HEAD"])
@authentication_classes([JWTAuthentication])
@permission_classes([Allowed])
def audience_image_response(request, path):
    model = ConversacionComunidad if path.startswith("conversaciones/") else Noticia
    if not model.objects.visibles_para(request.user).filter(imagen=path).exists():
        raise Http404
    return media_response(request, path)


def media_response(request, path):
    if path != posixpath.normpath(path.replace("\\", "/")) or path.startswith(("/", ".")):
        raise Http404
    private = path.split("/", 1)[0] in CHAT_FOLDERS
    if private:
        try:
            model, pk, field, name = signing.loads(request.GET.get("firma", ""), salt=SALT, max_age=86400)
        except (signing.BadSignature, ValueError, TypeError):
            raise Http404
        if name != path or field not in {"archivo", "imagen"}:
            raise Http404
        if model == "mensajeconversacion":
            records = MensajeConversacion.objects.filter(estado="ACTIVO")
        elif model == "mensajecomunidad":
            records = MensajeComunidad.objects.all()
        else:
            raise Http404
        if not records.filter(pk=pk, **{field: path}).exists():
            raise Http404
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    response["X-Content-Type-Options"] = "nosniff"
    if private:
        response["Cache-Control"] = "private, no-store"
    if response.get("Content-Type", "").split(";")[0] not in {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf"}:
        response["Content-Disposition"] = "attachment"
    return response
