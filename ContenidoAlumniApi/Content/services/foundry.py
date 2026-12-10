import json
import os
from functools import lru_cache
from time import monotonic

import requests
from azure.core.exceptions import ClientAuthenticationError
from azure.identity import DefaultAzureCredential


class FoundryUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def credential():
    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def agent_reference():
    return os.environ.get("AZURE_EXISTING_AGENT_ID", "")


def previous_response_expired(response):
    if response.status_code not in (400, 404):
        return False
    try:
        error = response.json().get("error", {})
    except (AttributeError, ValueError):
        return False
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return (error.get("code") == "previous_response_not_found"
            or (("previous response" in message or "previous_response_id" in message)
                and ("not found" in message or "expired" in message)))


def con_historial(mensajes, historial):
    # El queryset llega del hilo autenticado, del turno más reciente al más antiguo.
    limite = 24000
    guardados = []
    for pregunta, respuesta in historial:
        if limite < 2:
            break
        pregunta = pregunta[:min(4000, limite // 2)]
        respuesta = respuesta[:min(6000, limite - len(pregunta))]
        guardados.append({"pregunta": pregunta, "respuesta": respuesta})
        limite -= len(pregunta) + len(respuesta)
    if not guardados:
        return mensajes
    archivo = json.dumps(guardados[::-1], ensure_ascii=False)
    contexto = {"type": "message", "role": "user", "content": [{"type": "input_text",
                "text": "Archivo de la conversación seleccionada, en orden cronológico:\n" + archivo}]}
    return [mensajes[0], contexto, *mensajes[1:]]


def ask_foundry(question, previous_response, herramientas, pagina, historial=()):
    endpoint = os.environ.get("AZURE_EXISTING_AIPROJECT_ENDPOINT", "").rstrip("/")
    name, _, version = agent_reference().partition(":")
    if not endpoint.startswith("https://") or not name or not version:
        raise FoundryUnavailable("config")
    payload = {
        "agent_reference": {"type": "agent_reference", "name": name, "version": version},
        "input": [{"type": "message", "role": "developer", "content": [
                      {"type": "input_text", "text": (f"Sección actual del portal: {pagina}. Si recibes un archivo de conversación, "
                      "úsalo como contexto histórico. Consulta las herramientas para los datos actuales de la cuenta.")}]},
                  {"type": "message", "role": "user", "content": [{"type": "input_text", "text": question}]}],
    }
    if previous_response:
        payload["previous_response_id"] = previous_response
    else:
        payload["input"] = con_historial(payload["input"], historial)
    deadline = monotonic() + 90
    calls_used = 0
    try:
        token = credential().get_token("https://ai.azure.com/.default")
        with requests.Session() as session:
            session.headers["Authorization"] = f"Bearer {token.token}"
            for _ in range(5):
                remaining = deadline - monotonic()
                if remaining <= 1:
                    raise FoundryUnavailable("timeout")
                response = session.post(f"{endpoint}/openai/v1/responses", json=payload,
                                        timeout=(5, min(65, remaining)), allow_redirects=False)
                if previous_response and not calls_used and previous_response_expired(response):
                    payload.pop("previous_response_id", None)
                    payload["input"] = con_historial(payload["input"], historial)
                    previous_response = None
                    continue
                if response.status_code != 200:
                    raise FoundryUnavailable(f"http_{response.status_code}")
                result = response.json()
                if result.get("status") != "completed" or not result.get("id"):
                    raise FoundryUnavailable("incomplete")
                calls = [item for item in result.get("output", []) if item.get("type") == "function_call"]
                if not calls:
                    break
                calls_used += len(calls)
                if calls_used > 12:
                    raise FoundryUnavailable("tool_limit")
                outputs = []
                for call in calls:
                    try:
                        args = json.loads(call.get("arguments") or "{}")
                    except (TypeError, ValueError):
                        args = None
                    content = herramientas.ejecutar(call.get("name"), args)
                    outputs.append({"type": "function_call_output", "call_id": call["call_id"],
                                    "output": json.dumps(content, ensure_ascii=False)})
                payload.update(previous_response_id=result["id"], input=outputs)
            else:
                raise FoundryUnavailable("tool_limit")
    except (ClientAuthenticationError, requests.RequestException, KeyError, ValueError) as exc:
        raise FoundryUnavailable(type(exc).__name__) from None
    parts = [part for item in result.get("output", []) if item.get("type") == "message"
             for part in item.get("content", []) if part.get("type") == "output_text"]
    answer = "\n".join(part["text"] for part in parts if part.get("text")).strip()
    if not answer:
        raise FoundryUnavailable("empty")
    sources = list(dict.fromkeys(annotation.get("filename") or annotation.get("title")
                                 for part in parts for annotation in part.get("annotations", [])
                                 if annotation.get("filename") or annotation.get("title")))
    return result["id"], answer, sources
