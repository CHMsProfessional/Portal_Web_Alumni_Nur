import { useEffect, useRef, useState } from "react";
import { FaChevronRight, FaPen, FaTrashAlt } from "react-icons/fa";
import api from "../../services/Interceptors/interceptorsApiContent";

import { getErrorMessage } from "../../utils/errors";

export interface Hilo { id: number; titulo: string; actualizado: string }
export interface PaginaHilos { hilos: Hilo[]; siguiente: number | null }
const fecha = new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" });

export default function HistorialConversaciones({ actual, elegir, alEliminar }: {
    actual: number | null | undefined; elegir: (id: number) => void; alEliminar: (id: number) => void;
}) {
    const [hilos, setHilos] = useState<Hilo[]>([]);
    const [siguiente, setSiguiente] = useState<number | null>(null);
    const [cargando, setCargando] = useState(true);
    const [error, setError] = useState(false);
    const [operacion, setOperacion] = useState<{ hilo: Hilo; tipo: "nombre" | "borrar" } | null>(null);
    const [nombre, setNombre] = useState("");
    const [guardando, setGuardando] = useState(false);
    const [errorAccion, setErrorAccion] = useState("");
    const control = useRef<HTMLButtonElement | null>(null);
    const campo = useRef<HTMLInputElement>(null);
    const cancelar = useRef<HTMLButtonElement>(null);
    const encabezado = useRef<HTMLHeadingElement>(null);
    const peticion = useRef<AbortController | null>(null);
    async function cargar(antes: number | null) {
        peticion.current?.abort();
        const controller = new AbortController();
        peticion.current = controller;
        setCargando(true);
        setError(false);
        try {
            const { data } = await api.get<PaginaHilos>("asistente/hilos/", {
                params: antes ? { antes } : {}, signal: controller.signal,
            });
            if (controller.signal.aborted) return;
            setHilos(previous => antes ? [...previous, ...data.hilos.filter(h => !previous.some(p => p.id === h.id))] : data.hilos);
            setSiguiente(data.siguiente);
        } catch {
            if (!controller.signal.aborted) setError(true);
        } finally {
            if (!controller.signal.aborted) setCargando(false);
        }
    }
    useEffect(() => {
        void cargar(null);
        return () => peticion.current?.abort();
    }, []);
    useEffect(() => {
        if (operacion?.tipo === "nombre") { campo.current?.focus(); campo.current?.select(); }
        if (operacion?.tipo === "borrar") cancelar.current?.focus();
    }, [operacion]);

    function terminar(borrado = false) {
        setOperacion(null);
        setErrorAccion("");
        requestAnimationFrame(() => (borrado ? encabezado.current : control.current)?.focus());
    }
    function iniciar(hilo: Hilo, tipo: "nombre" | "borrar", boton: HTMLButtonElement) {
        control.current = boton;
        setNombre(hilo.titulo);
        setErrorAccion("");
        setOperacion({ hilo, tipo });
    }
    async function guardar() {
        if (!operacion || guardando) return;
        const { hilo, tipo } = operacion;
        const url = `asistente/hilos/${hilo.id}/`;
        setGuardando(true);
        setErrorAccion("");
        try {
            if (tipo === "nombre") {
                const { data } = await api.patch<{ titulo: string }>(url, { titulo: nombre.trim() });
                setHilos(prev => prev.map(h => h.id === hilo.id ? { ...h, titulo: data.titulo } : h));
            } else {
                await api.delete(url);
                setHilos(prev => prev.filter(h => h.id !== hilo.id));
                alEliminar(hilo.id);
            }
            terminar(tipo === "borrar");
        } catch (err) {
            setErrorAccion(getErrorMessage(err));
        } finally {
            setGuardando(false);
        }
    }
    return <section className="alumni-agent-history alumni-agent-threads" aria-label="Historial de conversaciones">
        <h3 tabIndex={-1} ref={encabezado}>Mis conversaciones</h3>
        {!hilos.length && !siguiente && !cargando && !error && <p>Aquí aparecerá tu primera conversación cuando envíes un mensaje.</p>}
        <ul>{hilos.map(h => <li key={h.id}>
            <div className="alumni-thread-row">
                <button className="alumni-thread-open" type="button" aria-current={h.id === actual ? "true" : undefined}
                    disabled={guardando} onClick={() => elegir(h.id)}>
                    <span><strong>{h.titulo}</strong><time dateTime={h.actualizado}>{fecha.format(new Date(h.actualizado))}</time></span>
                    <FaChevronRight aria-hidden="true" />
                </button>
                <button type="button" className="alumni-thread-action" aria-label={`Cambiar nombre de «${h.titulo}»`}
                    title="Cambiar nombre" disabled={guardando} onClick={e => iniciar(h, "nombre", e.currentTarget)}><FaPen /></button>
                <button type="button" className="alumni-thread-action danger" aria-label={`Eliminar «${h.titulo}»`}
                    title="Eliminar conversación" disabled={guardando} onClick={e => iniciar(h, "borrar", e.currentTarget)}><FaTrashAlt /></button>
            </div>
            {operacion?.hilo.id === h.id && <div className="alumni-thread-editor"
                onKeyDown={e => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); if (!guardando) terminar(); } }}>
                {operacion.tipo === "nombre" ? <form onSubmit={e => { e.preventDefault(); void guardar(); }}>
                    <label htmlFor="nombre-hilo">Nombre de la conversación</label>
                    <input id="nombre-hilo" ref={campo} maxLength={85} value={nombre} disabled={guardando}
                        onChange={e => setNombre(e.target.value)} />
                    <div><button type="button" disabled={guardando} onClick={() => terminar()}>Cancelar</button>
                        <button type="submit" disabled={guardando || !nombre.trim()}>Guardar nombre</button></div>
                </form> : <div role="group" aria-labelledby="confirmar-borrado-hilo">
                    <p id="confirmar-borrado-hilo">¿Eliminar «{h.titulo}» y sus mensajes de tu historial?</p>
                    <div><button ref={cancelar} type="button" disabled={guardando} onClick={() => terminar()}>Cancelar</button>
                        <button className="confirmar-borrado" type="button" disabled={guardando}
                            onClick={() => void guardar()}>Sí, eliminar</button></div>
                </div>}
                {errorAccion && <p role="alert">{errorAccion}</p>}
            </div>}
        </li>)}</ul>
        {cargando && <p role="status">Cargando conversaciones…</p>}
        {error && <p role="alert">No se pudo cargar el historial.</p>}
        {!cargando && (error || siguiente !== null) && <button className="alumni-agent-more" type="button"
            onClick={() => void cargar(siguiente)}>{error ? "Reintentar" : "Ver más conversaciones"}</button>}
    </section>;
}
