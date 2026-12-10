import { jwtDecode } from "jwt-decode";
import AuthService from "./AuthService";
import { resolveEnvUrl } from "../../utils/runtimeUrls";

export interface ConversationStatusEvent { estado?: string; detail?: string }
export interface ChatCallbacks<T> {
    onMensaje: (message: T) => void;
    onOpen?: () => void;
    onClose?: (event: CloseEvent) => void;
    onError?: (event: Event) => void;
    onEscribiendo?: (id?: number) => void;
    onEstadoConversacion?: (status: ConversationStatusEvent) => void;
    onAuthExpired?: () => void;
    onForbidden?: () => void;
    onNotFound?: () => void;
}

export class ChatSocket<T> {
    private socket: WebSocket | null = null;
    private timer?: number;
    private generation = 0;

    constructor(private readonly room: "comunidad" | "conversacion") {}

    connect(id: number, callbacks: ChatCallbacks<T>): void {
        this.disconnect();
        const generation = this.generation;
        let attempts = 0;
        let renewed = false;
        const open = async (forceRefresh = false) => {
            let token = AuthService.getAccessToken();
            if (token) {
                let expiry = 0;
                try { expiry = jwtDecode(token).exp ?? 0; } catch { /* Renovar una sesión ilegible. */ }
                if (forceRefresh || expiry < Date.now() / 1000 + 15) token = await AuthService.refreshSession();
            }
            if (generation !== this.generation) return;
            if (!token) { callbacks.onAuthExpired?.(); return; }
            const base = resolveEnvUrl(import.meta.env.VITE_WS_CONTENT_URL ||
                import.meta.env.VITE_API_CONTENT_URL?.replace(/\/api\/?$/, "").replace(/^http/, "ws"));
            const url = new URL(`/ws/${this.room}/${id}/`, new URL(base || "/", window.location.origin));
            if (url.protocol === "http:") url.protocol = "ws:";
            if (url.protocol === "https:") url.protocol = "wss:";
            url.searchParams.set("token", token);
            const socket = new WebSocket(url);
            this.socket = socket;
            socket.onopen = () => { attempts = 0; renewed = false; callbacks.onOpen?.(); };
            socket.onerror = event => callbacks.onError?.(event);
            socket.onmessage = event => {
                let data;
                try { data = JSON.parse(event.data); } catch { return; }
                switch (data?.type) {
                    case "mensaje": if (data.mensaje) callbacks.onMensaje(data.mensaje); break;
                    case "estado_conversacion": callbacks.onEstadoConversacion?.(data); break;
                    case "escribiendo": callbacks.onEscribiendo?.(data.user_id); break;
                    case "error": callbacks.onError?.(new Event("error")); break;
                }
            };
            socket.onclose = event => {
                if (generation !== this.generation) return;
                callbacks.onClose?.(event);
                if (event.code === 4003) { callbacks.onForbidden?.(); return; }
                if (event.code === 4004) { callbacks.onNotFound?.(); return; }
                if (event.code === 4001 || event.code === 4008) {
                    if (renewed) { callbacks.onAuthExpired?.(); return; }
                    renewed = true;
                    void open(true);
                    return;
                }
                this.timer = window.setTimeout(() => void open(), Math.min(30000, 1000 * 2 ** attempts++));
            };
        };
        void open();
    }

    sendTyping(): void {
        if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({type: "escribiendo"}));
    }

    disconnect(): void {
        this.generation++;
        window.clearTimeout(this.timer);
        if (this.socket) {
            this.socket.onclose = this.socket.onopen = this.socket.onerror = this.socket.onmessage = null;
            this.socket.close();
            this.socket = null;
        }
    }
}
