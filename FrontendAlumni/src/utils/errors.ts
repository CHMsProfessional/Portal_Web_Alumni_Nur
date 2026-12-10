import axios from "axios";

const serviceError = "No se pudo completar la operación. Vuelve a intentarlo.";

export function getErrorMessage(error: unknown): string {
    if (!axios.isAxiosError(error)) return serviceError;
    const response = error.response;
    if (!response) return "No se pudo conectar con el portal. Comprueba tu conexión.";
    if (response.status >= 500) return serviceError;
    if (response.status === 401) return "Vuelve a iniciar sesión para continuar.";
    if (response.status === 403) return "No tienes permiso para realizar esta acción.";
    if (response.status === 404) return "Este elemento ya no está disponible.";
    if (response.status === 429) return "Espera un momento antes de volver a intentarlo.";
    const data: unknown = response.data;
    if (!data || typeof data !== "object" || Array.isArray(data)) return serviceError;
    const messages: string[] = [];
    for (const [field, value] of Object.entries(data)) {
        if (["code", "traceback", "exception", "stack"].includes(field)) continue;
        const label = ["detail", "message", "error", "non_field_errors"].includes(field)
            ? "" : field.replace(/_/g, " ") + " · ";
        for (const item of Array.isArray(value) ? value : [value]) {
            if (typeof item !== "string" || item.length > 240 || /[<>]|traceback|exception|https?:\/\//i.test(item)) continue;
            messages.push(label + item);
        }
    }
    return messages.slice(0, 4).join(" ") || serviceError;
}
