import { FormEvent, PointerEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { isAxiosError } from "axios";
import { useLocation, useNavigate } from "react-router-dom";
import { FaArrowRight, FaHistory, FaPaperPlane, FaPlus, FaTimes } from "react-icons/fa";
import { Routes } from "../../routes/CONSTANTS";
import api from "../../services/Interceptors/interceptorsApiContent";
import AuthService from "../../services/alumni/AuthService";
import HistorialConversaciones, { PaginaHilos } from "./HistorialConversaciones";
import "./ChatBotFloating.css";

interface Accion { destino: string; etiqueta: string; id?: number }
interface Turno { solicitud: string; pregunta: string; respuesta: string; fuentes: string[]; acciones?: Accion[] }
interface PaginaTurnos { turnos: Turno[]; siguiente: number | null }
type Seleccion = number | null | undefined;
function seleccionGuardada(key: string): Seleccion {
    try {
        const valor = sessionStorage.getItem(key);
        if (valor === "nuevo") return null;
        const id = Number(valor);
        return Number.isSafeInteger(id) && id > 0 ? id : undefined;
    } catch { return undefined; }
}
type Posicion = { x: number; y: number };
const secciones: Record<string, string> = {
    inicio: Routes.HOME, perfil: Routes.USER.PROFILE(), editar_perfil: Routes.USER.EDIT,
    mis_cursos: Routes.CURSOS.ME, catalogo: Routes.CURSOS.LIST, comunidades: Routes.COMUNIDAD.HOME,
    noticias: Routes.NOTICIAS, eventos: Routes.EVENTOS, documentos: Routes.REPOSITORIO, servicios: Routes.SERVICIOS,
};
function rutaPara({ destino, id }: Accion) {
    if (Object.prototype.hasOwnProperty.call(secciones, destino)) return secciones[destino];
    if (!id || !Number.isSafeInteger(id) || id < 1) return null;
    if (destino === "curso" || destino === "inscripcion") return Routes.CURSOS.DETAIL_PARAM(id);
    if (destino === "comunidad") return Routes.COMUNIDAD.HUB_PARAM(id);
    if (destino === "noticia") return Routes.NOTICIAS_DETALLE_PARAM(id);
    return null;
}

const sugerencias = ["¿Qué cursos me recomiendas?", "¿Qué cursos hay disponibles?", "¿En qué comunidades estoy?"];

export default function ChatBotFloating() {
    const dialog = useRef<HTMLDialogElement>(null);
    const history = useRef<HTMLElement>(null);
    const pending = useRef<{ pregunta: string; solicitud: string; pagina: string } | null>(null);
    const busy = useRef(false);
    const drag = useRef<Posicion | null>(null);
    const [pos, setPos] = useState<Posicion | null>(null);
    const [visible, setVisible] = useState(false);
    const [turns, setTurns] = useState<Turno[]>([]);
    const [question, setQuestion] = useState("");
    const [sending, setSending] = useState("");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const storageKey = "alumni.asistente.hilo." + AuthService.getCurrentUserId();
    const [hilo, setHilo] = useState<Seleccion>(() => seleccionGuardada(storageKey));
    const hiloActual = useRef(hilo);
    hiloActual.current = hilo;
    const [iniciado, setIniciado] = useState(false);
    const [historial, setHistorial] = useState(false);
    const [antes, setAntes] = useState<number | null>(null);
    const [cargandoAnteriores, setCargandoAnteriores] = useState(false);
    const [intento, setIntento] = useState(0);
    const [falloLectura, setFalloLectura] = useState(false);
    const anteriores = useRef<AbortController | null>(null);
    const mantenerPosicion = useRef<{ alto: number; top: number } | null>(null);
    const location = useLocation();
    const navigate = useNavigate();

    useEffect(() => {
        const shortcut = (event: KeyboardEvent) => {
            if (event.altKey && event.shiftKey && event.code === "KeyC") {
                event.preventDefault();
                setVisible(value => !value);
            }
        };
        const resetPosition = () => setPos(null);
        window.addEventListener("keydown", shortcut);
        window.addEventListener("resize", resetPosition);
        return () => {
            window.removeEventListener("keydown", shortcut);
            window.removeEventListener("resize", resetPosition);
        };
    }, []);

    useEffect(() => {
        if (!visible) { dialog.current?.close(); return; }
        dialog.current?.showModal();
        setIniciado(true);
    }, [visible]);

    const elegir = useCallback((id: number | null) => {
        if (busy.current) return;
        setHistorial(false);
        try { sessionStorage.setItem(storageKey, id === null ? "nuevo" : String(id)); } catch { /* opcional */ }
        if (id === hilo) return;
        anteriores.current?.abort();
        mantenerPosicion.current = null;
        pending.current = null;
        setQuestion("");
        setTurns([]);
        setAntes(null);
        setCargandoAnteriores(false);
        setError("");
        setFalloLectura(false);
        setLoading(id !== null);
        setHilo(id);
    }, [hilo, storageKey]);

    useEffect(() => {
        if (!iniciado || hilo === null) return;
        const controller = new AbortController();
        setLoading(true);
        setFalloLectura(false);
        setError("");
        async function cargar() {
            try {
                if (hilo === undefined) {
                    const { data } = await api.get<PaginaHilos>("asistente/hilos/", { signal: controller.signal });
                    if (!controller.signal.aborted) elegir(data.hilos[0]?.id ?? null);
                } else {
                    const { data } = await api.get<PaginaTurnos>(`asistente/hilos/${hilo}/`, { signal: controller.signal });
                    if (!controller.signal.aborted) {
                        setTurns(data.turnos);
                        setAntes(data.siguiente);
                    }
                }
            } catch (err) {
                if (!controller.signal.aborted && isAxiosError(err) && err.response?.status === 404) {
                    elegir(null);
                    return;
                }
                if (!controller.signal.aborted) {
                    setError("No se pudo cargar la conversación.");
                    setFalloLectura(true);
                }
            } finally {
                if (!controller.signal.aborted) setLoading(false);
            }
        }
        void cargar();
        return () => { controller.abort(); anteriores.current?.abort(); };
    }, [iniciado, hilo, elegir, intento]);

    useLayoutEffect(() => {
        const panel = history.current;
        if (!visible || !panel) return;
        const ancla = mantenerPosicion.current;
        panel.scrollTop = ancla ? ancla.top + panel.scrollHeight - ancla.alto : panel.scrollHeight;
        mantenerPosicion.current = null;
    }, [turns, sending, visible, historial]);

    async function cargarAnteriores() {
        if (!hilo || !antes || cargandoAnteriores || busy.current) return;
        const controller = new AbortController();
        anteriores.current = controller;
        setCargandoAnteriores(true);
        setError("");
        try {
            const { data } = await api.get<PaginaTurnos>(`asistente/hilos/${hilo}/`, {
                params: { antes }, signal: controller.signal,
            });
            if (controller.signal.aborted) return;
            if (history.current) mantenerPosicion.current = { alto: history.current.scrollHeight, top: history.current.scrollTop };
            setTurns(current => [...data.turnos, ...current]);
            setAntes(data.siguiente);
        } catch {
            if (!controller.signal.aborted) setError("No se pudieron cargar los mensajes anteriores.");
        } finally {
            if (!controller.signal.aborted) setCargandoAnteriores(false);
        }
    }

    async function enviar(text: string) {
        const pregunta = text.trim();
        if (!pregunta || busy.current || loading || falloLectura || hilo === undefined || cargandoAnteriores) return;
        if (pending.current?.pregunta !== pregunta) {
            pending.current = { pregunta, solicitud: crypto.randomUUID(), pagina: location.pathname };
        }
        busy.current = true;
        setSending(pregunta);
        setQuestion("");
        setError("");
        try {
            const url = hilo === null ? "asistente/hilos/" : `asistente/hilos/${hilo}/`;
            const { data } = await api.post<Turno & { hilo: number }>(url, pending.current, { timeout: 110000 });
            if (hilo === null) {
                setHilo(data.hilo);
                try { sessionStorage.setItem(storageKey, String(data.hilo)); } catch { /* opcional */ }
            }
            setTurns(previous => [...previous.filter(t => t.solicitud !== data.solicitud), data]);
            pending.current = null;
        } catch {
            setQuestion(pregunta);
            setError("No se pudo completar la consulta. Puedes volver a enviarla.");
        } finally {
            busy.current = false;
            setSending("");
        }
    }

    function abrir(accion: Accion) {
        const ruta = rutaPara(accion);
        if (!ruta) return;
        setVisible(false);
        navigate(ruta, { state: accion.destino === "inscripcion" ? { revisarInscripcion: accion.id } : null });
    }

    function startDrag(event: PointerEvent<HTMLElement>) {
        if (event.button !== 0 || !dialog.current || !window.matchMedia("(min-width: 641px)").matches ||
            (event.target as HTMLElement).closest("button")) return;
        const rect = dialog.current.getBoundingClientRect();
        drag.current = { x: event.clientX - rect.left, y: event.clientY - rect.top };
        event.currentTarget.setPointerCapture(event.pointerId);
    }

    function moveDrag(event: PointerEvent<HTMLElement>) {
        if (!drag.current || !dialog.current) return;
        const panel = dialog.current.getBoundingClientRect();
        setPos({
            x: Math.max(0, Math.min(innerWidth - panel.width, event.clientX - drag.current.x)),
            y: Math.max(0, Math.min(innerHeight - panel.height, event.clientY - drag.current.y)),
        });
    }

    function submit(event: FormEvent) {
        event.preventDefault();
        void enviar(question);
    }

    return <>
        <button type="button" className="alumni-agent-launch" aria-label="Abrir asistente virtual Alumni NUR"
            aria-haspopup="dialog" aria-keyshortcuts="Alt+Shift+C" aria-expanded={visible} onClick={() => setVisible(true)}><img src="/asistente-alumni.webp" alt="" /></button>
        <dialog className="alumni-agent" ref={dialog} aria-labelledby="alumni-agent-title"
            style={pos ? { left: pos.x, top: pos.y, right: "auto", bottom: "auto" } : undefined}
            onClose={() => setVisible(false)} onClick={event => {
                if (event.target !== dialog.current) return;
                const box = dialog.current.getBoundingClientRect();
                if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) setVisible(false);
            }}>
            <header className="alumni-agent-head" onPointerDown={startDrag} onPointerMove={moveDrag}
                onLostPointerCapture={() => { drag.current = null; }}>
                <span className="alumni-agent-mark" aria-hidden="true"><img src="/asistente-alumni.webp" alt="" /></span>
                <h2 id="alumni-agent-title">Asistente Alumni NUR</h2>
                <button type="button" aria-label="Cerrar asistente" onClick={() => setVisible(false)}><FaTimes /></button>
            </header>
            <nav className="alumni-agent-nav" aria-label="Conversaciones del asistente">
                <button type="button" disabled={!!sending} aria-pressed={historial} onClick={() => setHistorial(value => !value)}>
                    <FaHistory aria-hidden="true" />{historial ? "Volver al chat" : "Historial"}
                </button>
                <button type="button" disabled={!!sending || (hilo === null && !historial && !turns.length)}
                    onClick={() => elegir(null)}><FaPlus aria-hidden="true" />Nuevo chat</button>
            </nav>
            {historial ? <HistorialConversaciones actual={hilo} elegir={elegir} alEliminar={id => {
                if (id === hiloActual.current) { elegir(null); setHistorial(true); }
            }} /> : <>
            <section className="alumni-agent-history" ref={history} role="log" aria-label="Conversación" aria-live="polite">
                {antes !== null && <button className="alumni-agent-more" type="button" disabled={cargandoAnteriores || !!sending}
                    onClick={() => void cargarAnteriores()}>{cargandoAnteriores ? "Cargando…" : "Ver mensajes anteriores"}</button>}
                {!falloLectura && !turns.length && !sending && (loading || hilo === undefined ? <p role="status">Cargando conversación…</p> :
                    <div className="alumni-agent-welcome"><h3>¿En qué te ayudo?</h3>
                        <p>Puedo orientarte en el portal y sugerirte cursos según tu carrera y tus intereses.</p>
                        <div className="alumni-agent-suggestions">{sugerencias.map(text =>
                            <button type="button" key={text} onClick={() => void enviar(text)}>{text}<FaArrowRight /></button>)}</div>
                    </div>)}
                {turns.map(turn => <div className="alumni-agent-turn" key={turn.solicitud}>
                    <p className="alumni-agent-question"><span className="visually-hidden">Tú: </span>{turn.pregunta}</p>
                    <div className="alumni-agent-reply">
                        <p className="alumni-agent-answer">{turn.respuesta.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
                            part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2,-2)}</strong> : part)}</p>
                        {!!turn.fuentes?.length && <small>Fuentes · {turn.fuentes.join(" · ")}</small>}
                        {!!turn.acciones?.length && <div className="alumni-agent-actions">{turn.acciones.filter(a => rutaPara(a)).map(a =>
                            <button key={a.destino + (a.id ?? "")} type="button" onClick={() => abrir(a)}>{a.etiqueta}<FaArrowRight /></button>)}</div>}
                    </div>
                </div>)}
                {sending && <div className="alumni-agent-turn"><p className="alumni-agent-question">{sending}</p>
                    <p className="alumni-agent-answer" role="status">Consultando…</p></div>}
            </section>
            <form onSubmit={submit}>
                {error && <p role="alert">{error} {falloLectura && <button className="alumni-agent-more" type="button"
                    onClick={() => setIntento(value => value + 1)}>Reintentar</button>}</p>}
                <div className="alumni-agent-compose">
                    <label className="visually-hidden" htmlFor="alumni-agent-input">Tu pregunta</label>
                    <textarea id="alumni-agent-input" placeholder="Escribe tu pregunta…" maxLength={4000}
                        rows={1} value={question} disabled={loading || hilo === undefined || falloLectura} readOnly={!!sending} onChange={e => setQuestion(e.target.value)}
                        onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
                    <button type="submit" aria-label="Enviar" title="Enviar" disabled={!question.trim() || !!sending || loading || falloLectura || hilo === undefined || cargandoAnteriores}><FaPaperPlane /></button>
                </div>
            </form></>}
        </dialog>
    </>;
}
