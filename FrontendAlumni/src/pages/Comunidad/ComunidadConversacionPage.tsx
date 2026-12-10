/* eslint-disable react-hooks/exhaustive-deps */
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Spinner } from "react-bootstrap";
import "animate.css";
import {
    FaArrowLeft,
    FaCircleCheck,
    FaCircleExclamation,
    FaComments,
    FaLock,
    FaLockOpen,
    FaPaperPlane,
    FaRotateRight,
    FaTriangleExclamation,
    FaUserPen,
    FaUsers,
    FaWifi,
    FaWind,
} from "react-icons/fa6";

import "./ComunidadConversacionPage.css";
import { contentMediaSrc } from "../../utils/media";

import { Routes } from "../../routes/CONSTANTS";
import { Comunidad } from "../../models/Comunidad/Comunidad";
import { ConversacionComunidad } from "../../models/Comunidad/ConversacionComunidad";
import { MensajeConversacion } from "../../models/Comunidad/MensajeConversacion";
import { UsuarioPerfil } from "../../models/Usuario/UsuarioPerfil";

import UserAlumniService from "../../services/alumni/UserAlumniService";
import { ComunidadService } from "../../services/alumni/ComunidadService";
import { ConversacionComunidadService } from "../../services/alumni/ConversacionComunidadService";
import { MensajeConversacionService } from "../../services/alumni/MensajeConversacionService";
import ConversationWebSocketService from "../../services/alumni/ConversationWebSocketService";

const operationError = "No se pudo completar la operación. Vuelve a intentarlo.";

const normalizeText = (value?: string | null): string => value?.trim() ?? "";

const formatDateTime = (value?: string | null): string => {
    if (!value) return "Sin fecha";
    try {
        return new Date(value).toLocaleString("es-BO", {
            year: "numeric",
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
        });
    } catch {
        return value;
    }
};

type ConnectionStatus =
    | "connecting"
    | "connected"
    | "disconnected"
    | "reconnecting"
    | "error"
    | "expired"
    | "forbidden"
    | "not-found"
    | "closed";

type ConversationStateAction = "closing" | "reopening" | null;

const ComunidadConversacionPage = () => {
    const params = useParams();
    const navigate = useNavigate();

    const comunidadIdRaw = params.comunidadId ?? params.id;
    const conversacionIdRaw = params.conversacionId;

    const comunidadId = Number(comunidadIdRaw);
    const conversationId = Number(conversacionIdRaw);

    const [perfil, setPerfil] = useState<UsuarioPerfil | null>(() =>
        UserAlumniService.getCachedPerfilCompleto()
    );
    const [comunidad, setComunidad] = useState<Comunidad | null>(null);
    const [conversacion, setConversacion] = useState<ConversacionComunidad | null>(null);
    const [mensajes, setMensajes] = useState<MensajeConversacion[]>([]);
    const [loading, setLoading] = useState<boolean>(true);
    const [refreshing, setRefreshing] = useState<boolean>(false);
    const [sending, setSending] = useState<boolean>(false);
    const [pageError, setPageError] = useState<string>("");
    const [socketStatus, setSocketStatus] = useState<ConnectionStatus>("connecting");
    const [socketMessage, setSocketMessage] = useState<string>("");
    const [attachment, setAttachment] = useState<File | null>(null);
    const [editingId, setEditingId] = useState<number | null>(null);
    const [editText, setEditText] = useState("");
    const fileInput = useRef<HTMLInputElement>(null);
    const viewGeneration = useRef(0);
    const eventsDuringLoad = useRef<MensajeConversacion[] | null>(null);
    const [input, setInput] = useState<string>("");
    const [typingUserId, setTypingUserId] = useState<number | null>(null);
    const [stateAction, setStateAction] = useState<ConversationStateAction>(null);

    const socketServiceRef = useRef<ConversationWebSocketService | null>(null);
    const typingTimeoutRef = useRef<number | null>(null);
    const messagesContainerRef = useRef<HTMLDivElement | null>(null);

    const usuario = perfil?.usuario ?? null;
    const usuarioId = usuario?.user?.id ?? null;
    const perfilId = usuario?.id ?? null;


    const pertenece = useMemo(() => {
        if (!comunidad || !perfilId) return false;

        if (typeof comunidad.pertenece_usuario_actual === "boolean") {
            return comunidad.pertenece_usuario_actual;
        }

        return (comunidad.usuarios ?? []).includes(perfilId);
    }, [comunidad, perfilId]);

    const estaAbierta = useMemo(() => {
        if (!conversacion) return false;
        return conversacion.estado === "ABIERTA" && conversacion.activa !== false;
    }, [conversacion]);

    const puedeEscribir = useMemo(() => {
        if (!conversacion) return false;
        return Boolean(conversacion.puede_escribir) && estaAbierta;
    }, [conversacion, estaAbierta]);

    const puedeCerrar = useMemo(() => {
        if (!conversacion) return false;
        return estaAbierta && Boolean(conversacion.puede_cerrar);
    }, [conversacion, estaAbierta]);

    const puedeReabrir = useMemo(() => {
        if (!conversacion) return false;
        return !estaAbierta && Boolean(conversacion.puede_reabrir);
    }, [conversacion, estaAbierta]);

    const mensajesOrdenados = useMemo(() => {
        return [...mensajes].sort((a, b) => {
            const fechaA = a.fecha_envio ? new Date(a.fecha_envio).getTime() : 0;
            const fechaB = b.fecha_envio ? new Date(b.fecha_envio).getTime() : 0;
            return fechaA - fechaB;
        });
    }, [mensajes]);

    const totalMiembros = comunidad?.total_miembros ?? comunidad?.usuarios?.length ?? 0;

    const scrollMessagesToBottom = (behavior: ScrollBehavior = "smooth") => {
        const container = messagesContainerRef.current;
        if (!container) return;

        requestAnimationFrame(() => {
            container.scrollTo({
                top: container.scrollHeight,
                behavior,
            });
        });
    };

    const mergeMensaje = (nuevoMensaje: MensajeConversacion) => {
        eventsDuringLoad.current?.push(nuevoMensaje);
        setMensajes((prev) => {
            if (nuevoMensaje.estado === "ELIMINADO") return prev.filter(item => item.id !== nuevoMensaje.id);
            const exists = prev.some((item) => item.id === nuevoMensaje.id);
            if (exists) {
                return prev.map((item) =>
                    item.id === nuevoMensaje.id ? { ...item, ...nuevoMensaje } : item
                );
            }
            return [...prev, nuevoMensaje];
        });
    };

    const clearTypingIndicator = () => {
        setTypingUserId(null);
        if (typingTimeoutRef.current) {
            window.clearTimeout(typingTimeoutRef.current);
            typingTimeoutRef.current = null;
        }
    };

    const closeSocket = () => {
        socketServiceRef.current?.disconnect();
        socketServiceRef.current = null;
        clearTypingIndicator();
    };

    const handleSocketEstado = () => {
        void cargarPagina(true);
    };

    const connectSocket = () => {
        closeSocket();
        const service = new ConversationWebSocketService();
        socketServiceRef.current = service;
        setSocketStatus("connecting");
        service.connect(conversationId, {
            onOpen: () => {
                setSocketStatus("connected");
                setSocketMessage("");
                void cargarPagina(true);
            },
            onMensaje: mergeMensaje,
            onEscribiendo: (id) => {
                if (!id || id === usuarioId) return;
                clearTypingIndicator();
                setTypingUserId(id);
                typingTimeoutRef.current = window.setTimeout(() => setTypingUserId(null), 1800);
            },
            onEstadoConversacion: handleSocketEstado,
            onAuthExpired: () => { setSocketStatus("expired"); setSocketMessage("Vuelve a iniciar sesión."); },
            onForbidden: () => setSocketStatus("forbidden"),
            onNotFound: () => setSocketStatus("not-found"),
            onClose: () => setSocketStatus("reconnecting"),
        });
    };

    const cargarPagina = async (silent = false): Promise<void> => {
        if (
            !Number.isFinite(comunidadId) ||
            comunidadId <= 0 ||
            !Number.isFinite(conversationId) ||
            conversationId <= 0
        ) {
            setPageError("Los identificadores de comunidad o conversación no son válidos.");
            setLoading(false);
            return;
        }

        const generation = ++viewGeneration.current;
        const updates: MensajeConversacion[] = [];
        eventsDuringLoad.current = updates;
        if (silent) {
            setRefreshing(true);
        } else {
            setLoading(true);
        }

        setPageError("");

        try {
            const [perfilData, comunidadData, conversacionData, mensajesData] = await Promise.all([
                UserAlumniService.loadPerfilCompleto(false),
                ComunidadService.get(comunidadId),
                ConversacionComunidadService.get(conversationId),
                MensajeConversacionService.list({
                    conversacion: conversationId,
                    ordering: "fecha_envio",
                }),
            ]);

            if (generation !== viewGeneration.current) return;
            if (conversacionData?.comunidad !== comunidadId) {
                throw new Error("La conversación no pertenece a la comunidad solicitada.");
            }

            setPerfil(perfilData ?? null);
            setComunidad(comunidadData ?? null);
            setConversacion(conversacionData ?? null);
            const current = new Map((mensajesData ?? []).map(message => [message.id, message]));
            for (const update of updates) {
                if (update.estado === "ELIMINADO") current.delete(update.id);
                else current.set(update.id, update);
            }
            setMensajes([...current.values()]);


        } catch (err) {
            if (generation !== viewGeneration.current) return;
            const message = operationError;

            if (silent) {
                setSocketMessage(message);
            } else {
                setPageError(message);
            }
        } finally {
            if (generation === viewGeneration.current) {
                eventsDuringLoad.current = null;
                setRefreshing(false);
                setLoading(false);
            }
        }
    };

    useEffect(() => {
        setMensajes([]);
        setInput("");
        setAttachment(null);
        setEditingId(null);
        void cargarPagina();
        return () => { viewGeneration.current++; };
    }, [comunidadId, conversationId]);

    useEffect(() => {
        if (!loading && conversacion?.id === conversationId && pertenece) connectSocket();
        return closeSocket;
    }, [loading, conversationId, conversacion?.id, pertenece]);

    useEffect(() => {
        scrollMessagesToBottom("auto");
    }, [mensajesOrdenados.length, typingUserId]);

    const handleSendMessage = async () => {
        const contenido = normalizeText(input);

        if ((!contenido && !attachment) || sending || !puedeEscribir) return;
        setSending(true);
        try {
            const result = await MensajeConversacionService.create({
                conversacion: conversationId, contenido,
                imagen: attachment?.type.startsWith("image/") ? attachment : null,
                archivo: attachment && !attachment.type.startsWith("image/") ? attachment : null,
            });
            mergeMensaje(result);
            setInput("");
            setAttachment(null);
            if (fileInput.current) fileInput.current.value = "";
            setSocketMessage("");
        } catch (err) {
            setSocketMessage(operationError);
        } finally {
            setSending(false);
        }
    };

    const updateMessage = async (id: number, remove = false) => {
        if (remove && !window.confirm("¿Eliminar este mensaje?")) return;
        try {
            if (remove) {
                await MensajeConversacionService.delete(id);
                mergeMensaje({id, estado: "ELIMINADO"});
            } else {
                mergeMensaje(await MensajeConversacionService.patch(id, {contenido: editText.trim()}));
            }
            setEditingId(null);
        } catch (err) { setSocketMessage(operationError); }
    };

    const handleTyping = (value: string) => {
        setInput(value);

        if (value.trim().length > 0) {
            try {
                socketServiceRef.current?.sendTyping();
            } catch {
                //
            }
        }
    };

    const handleCerrarConversacion = async () => {
        if (!conversacion?.id || !puedeCerrar || stateAction) return;

        try {
            setStateAction("closing");

            const actualizada = await ConversacionComunidadService.cerrar(conversacion.id);

            setConversacion(actualizada);
            setInput("");
            clearTypingIndicator();
        } catch (error) {
            setSocketMessage(operationError);
        } finally {
            setStateAction(null);
        }
    };

    const handleReabrirConversacion = async () => {
        if (!conversacion?.id || !puedeReabrir || stateAction) return;

        try {
            setStateAction("reopening");

            const actualizada = await ConversacionComunidadService.reabrir(conversacion.id);

            setConversacion(actualizada);
        } catch (error) {
            setSocketMessage(operationError);
        } finally {
            setStateAction(null);
        }
    };

    const handleRefreshConversation = async () => {
        if (refreshing || loading) return;
        await cargarPagina(true);
    };

    const getConnectionBadge = () => {
        switch (socketStatus) {
            case "connected":
                return {
                    icon: <FaWifi />,
                    text: "Conectado",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--ok",
                };
            case "connecting":
            case "reconnecting":
                return {
                    icon: <FaRotateRight />,
                    text: socketStatus === "reconnecting" ? "Reconectando" : "Conectando",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--warn",
                };
            case "closed":
                return {
                    icon: <FaLock />,
                    text: "Cerrada",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--closed",
                };
            case "forbidden":
                return {
                    icon: <FaTriangleExclamation />,
                    text: "Sin acceso",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--error",
                };
            case "expired":
                return {
                    icon: <FaWind />,
                    text: "Sesión expirada",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--error",
                };
            case "not-found":
                return {
                    icon: <FaTriangleExclamation />,
                    text: "No encontrada",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--error",
                };
            default:
                return {
                    icon: <FaWind />,
                    text: "Desconectado",
                    className: "comunidad-conversacion__status comunidad-conversacion__status--error",
                };
        }
    };

    const connectionBadge = getConnectionBadge();

    if (loading) {
        return (
            <div className="comunidad-conversacion-page">
                <div className="container py-5">
                    <div className="comunidad-conversacion-state animate__animated animate__fadeIn">
                        <Spinner animation="border" role="status" />
                        <h3>Cargando conversación</h3>
                        <p className="mb-0">
                            Estamos preparando el historial y la conexión en tiempo real.
                        </p>
                    </div>
                </div>
            </div>
        );
    }

    if (pageError || !comunidad || !conversacion) {
        return (
            <div className="comunidad-conversacion-page">
                <div className="container py-5">
                    <div className="comunidad-conversacion-state comunidad-conversacion-state--error animate__animated animate__fadeIn">
                        <FaTriangleExclamation />
                        <h3>No fue posible cargar la conversación</h3>
                        <p>{pageError || "La conversación solicitada no está disponible."}</p>

                        <div className="comunidad-conversacion-state__actions">
                            <button
                                type="button"
                                className="nur-btn nur-btn--ghost"
                                onClick={() =>
                                    Number.isFinite(comunidadId) && comunidadId > 0
                                        ? navigate(Routes.COMUNIDAD.CONVERSACIONES_PARAM(comunidadId))
                                        : navigate(Routes.COMUNIDAD.HOME)
                                }
                            >
                                <FaArrowLeft />
                                <span>Volver a conversaciones</span>
                            </button>

                            <button
                                type="button"
                                className="nur-btn nur-btn--primary"
                                onClick={() => void cargarPagina()}
                            >
                                <FaRotateRight />
                                <span>Reintentar</span>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="comunidad-conversacion-page">
            <section className="comunidad-conversacion-hero animate__animated animate__fadeIn">
                <div className="container">
                    <div className="comunidad-conversacion-hero__top">
                        <div className="comunidad-conversacion-hero__left">
                            <h1 className="comunidad-conversacion-hero__title">
                                {conversacion.titulo}
                            </h1>

                            <p className="comunidad-conversacion-hero__text">
                                {normalizeText(conversacion.descripcion) ||
                                    "Espacio temático de intercambio dentro de la comunidad Alumni."}
                            </p>

                            <div className="comunidad-conversacion-hero__chips">
                                <span className="comunidad-conversacion-hero__chip">
                                    <FaUsers />
                                    {totalMiembros} miembro{totalMiembros !== 1 ? "s" : ""}
                                </span>

                                <span className="comunidad-conversacion-hero__chip comunidad-conversacion-hero__chip--soft">
                                    {estaAbierta ? <FaLockOpen /> : <FaLock />}
                                    {estaAbierta ? "Abierta" : "Cerrada"}
                                </span>

                                <span className={connectionBadge.className}>
                                    {connectionBadge.icon}
                                    <span>{connectionBadge.text}</span>
                                </span>
                            </div>
                        </div>

                        <div className="comunidad-conversacion-hero__actions">
                            <button
                                type="button"
                                className="nur-btn nur-btn--ghost-light"
                                onClick={() =>
                                    navigate(Routes.COMUNIDAD.CONVERSACIONES_PARAM(comunidadId))
                                }
                            >
                                <FaArrowLeft />
                                <span>Volver a conversaciones</span>
                            </button>

                            <button
                                type="button"
                                className="nur-btn nur-btn--ghost-light"
                                onClick={() => void handleRefreshConversation()}
                                disabled={refreshing || stateAction !== null}
                            >
                                {refreshing ? (
                                    <>
                                        <Spinner size="sm" />
                                        <span>Actualizando...</span>
                                    </>
                                ) : (
                                    <>
                                        <FaRotateRight />
                                        <span>Actualizar chat</span>
                                    </>
                                )}
                            </button>

                            {puedeCerrar && (
                                <button
                                    type="button"
                                    className="nur-btn nur-btn--secondary"
                                    onClick={() => void handleCerrarConversacion()}
                                    disabled={stateAction !== null || refreshing}
                                >
                                    {stateAction === "closing" ? (
                                        <>
                                            <Spinner size="sm" />
                                            <span>Cerrando...</span>
                                        </>
                                    ) : (
                                        <>
                                            <FaLock />
                                            <span>Cerrar conversación</span>
                                        </>
                                    )}
                                </button>
                            )}

                            {puedeReabrir && (
                                <button
                                    type="button"
                                    className="nur-btn nur-btn--primary"
                                    onClick={() => void handleReabrirConversacion()}
                                    disabled={stateAction !== null || refreshing}
                                >
                                    {stateAction === "reopening" ? (
                                        <>
                                            <Spinner size="sm" />
                                            <span>Reabriendo...</span>
                                        </>
                                    ) : (
                                        <>
                                            <FaLockOpen />
                                            <span>Reabrir conversación</span>
                                        </>
                                    )}
                                </button>
                            )}


                        </div>
                    </div>
                </div>
            </section>

            <section className="comunidad-conversacion-content">
                <div className="container">
                    <div className="comunidad-conversacion-layout">
                        <aside className="comunidad-conversacion-side animate__animated animate__fadeInLeft">
                            <div className="comunidad-conversacion-sideCard">
                                <h3>Resumen</h3>

                                <div className="comunidad-conversacion-sideCard__list">
                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Comunidad</span>
                                        <span className="value">{comunidad.nombre}</span>
                                    </div>

                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Mensajes</span>
                                        <span className="value">{mensajesOrdenados.length}</span>
                                    </div>

                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Estado</span>
                                        <span className="value">
                                            {estaAbierta ? "ABIERTA" : "CERRADA"}
                                        </span>
                                    </div>

                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Puedes escribir</span>
                                        <span className="value">{puedeEscribir ? "Sí" : "No"}</span>
                                    </div>

                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Gestión</span>
                                        <span className="value">
                                            {puedeCerrar
                                                ? "Puedes cerrar"
                                                : puedeReabrir
                                                    ? "Puedes reabrir"
                                                    : "Solo lectura"}
                                        </span>
                                    </div>

                                    <div className="comunidad-conversacion-sideCard__item">
                                        <span className="label">Última actividad</span>
                                        <span className="value">
                                            {formatDateTime(
                                                conversacion.ultimo_mensaje_at ||
                                                conversacion.fecha_creacion
                                            )}
                                        </span>
                                    </div>
                                </div>
                            </div>

                            {socketMessage && (
                                <div className="comunidad-conversacion-sideCard comunidad-conversacion-sideCard--notice">
                                    <h3>Estado del canal</h3>
                                    <p>{socketMessage}</p>
                                </div>
                            )}
                        </aside>

                        <div className="comunidad-conversacion-chat animate__animated animate__fadeInUp">
                            <div className="comunidad-conversacion-chat__header">
                                <div>
                                    <h2>Mensajes</h2>
                                </div>

                                <div className="comunidad-conversacion-chat__badges">
                                    <span className="comunidad-conversacion-chat__badge">
                                        <FaCircleCheck />
                                        {pertenece ? "Miembro" : "Solo lectura"}
                                    </span>
                                </div>
                            </div>

                            <div
                                ref={messagesContainerRef}
                                className="comunidad-conversacion-chat__messages"
                            >
                                {mensajesOrdenados.length === 0 ? (
                                    <div className="comunidad-conversacion-chat__empty">
                                        <FaComments />
                                        <h3>Aún no hay mensajes</h3>
                                        <p>
                                            {puedeEscribir
                                                ? "Esta conversación todavía no tiene actividad. Envía el primer mensaje."
                                                : "Esta conversación todavía no tiene actividad y actualmente está en modo lectura."}
                                        </p>
                                    </div>
                                ) : (
                                    mensajesOrdenados.map((mensaje) => {
                                        const isMine = usuarioId !== null && mensaje.autor_id === usuarioId;

                                        return (
                                            <article
                                                key={
                                                    mensaje.id ??
                                                    `${mensaje.fecha_envio}-${mensaje.contenido}`
                                                }
                                                className={`comunidad-conversacion-message ${isMine
                                                        ? "comunidad-conversacion-message--mine"
                                                        : "comunidad-conversacion-message--other"
                                                    }`}
                                            >
                                                <div className="comunidad-conversacion-message__meta">
                                                    <span className="author">
                                                        {isMine
                                                            ? "Tú"
                                                            : `Usuario ${mensaje.autor_id ?? "?"}`}
                                                    </span>
                                                    <span className="date">
                                                        {formatDateTime(mensaje.fecha_envio)}
                                                    </span>
                                                </div>

                                                <div className="comunidad-conversacion-message__bubble">
                                                    {editingId === mensaje.id ? <form onSubmit={e => { e.preventDefault(); if (mensaje.id) void updateMessage(mensaje.id); }}>
                                                        <input aria-label="Texto del mensaje" value={editText} onChange={e => setEditText(e.target.value)} />
                                                        <button type="submit" disabled={!editText.trim()}>Guardar</button>
                                                        <button type="button" onClick={() => setEditingId(null)}>Cancelar</button>
                                                    </form> : mensaje.contenido && <p>{mensaje.contenido}{mensaje.editado && <small> · editado</small>}</p>}
                                                    {mensaje.imagen && <a href={contentMediaSrc(mensaje.imagen)} target="_blank" rel="noreferrer"><img src={contentMediaSrc(mensaje.imagen)} alt="Imagen compartida" style={{maxWidth:"100%",maxHeight:260}} /></a>}
                                                    {mensaje.archivo && <a href={contentMediaSrc(mensaje.archivo)} target="_blank" rel="noreferrer">Abrir archivo adjunto</a>}
                                                    {mensaje.id && editingId !== mensaje.id && <div>
                                                        {isMine && <button className="btn btn-link btn-sm" onClick={() => { setEditingId(mensaje.id!); setEditText(mensaje.contenido ?? ""); }}>Editar</button>}
                                                        {usuarioId !== null && conversacion?.creador_id === usuarioId && <button className="btn btn-link btn-sm" onClick={() => void updateMessage(mensaje.id!, true)}>Eliminar</button>}
                                                    </div>}
                                                </div>
                                            </article>
                                        );
                                    })
                                )}

                                {typingUserId && typingUserId !== usuarioId && (
                                    <div className="comunidad-conversacion-typing">
                                        <FaUserPen />
                                        <span>El usuario {typingUserId} está escribiendo...</span>
                                    </div>
                                )}
                            </div>

                            <div className="comunidad-conversacion-chat__composer">
                                {!estaAbierta || !puedeEscribir ? (
                                    <div className="comunidad-conversacion-chat__blocked">
                                        <FaCircleExclamation />
                                        <span>
                                            {!estaAbierta
                                                ? "La conversación está cerrada. Solo se permite lectura hasta que se reabra."
                                                : "Tu usuario no tiene permiso de escritura en esta conversación."}
                                        </span>
                                    </div>
                                ) : (
                                    <>
                                        <textarea
                                            className="comunidad-conversacion-chat__input"
                                            rows={2}
                                            value={input}
                                            onChange={(e) => handleTyping(e.target.value)}
                                            placeholder="Escribe un mensaje…"
                                            disabled={

                                                sending ||
                                                refreshing ||
                                                stateAction !== null
                                            }
                                        />

                                        <div className="comunidad-conversacion-chat__actions">
                                            <small>
                                                <label>Adjuntar archivo <input ref={fileInput} type="file" disabled={sending} onChange={e => setAttachment(e.target.files?.[0] ?? null)} /></label>
                                            </small>

                                            <button
                                                type="button"
                                                className="nur-btn nur-btn--primary"
                                                onClick={() => void handleSendMessage()}
                                                disabled={
                                                    sending ||
                                                    refreshing ||
                                                    stateAction !== null ||

                                                    (!attachment && normalizeText(input).length === 0)
                                                }
                                            >
                                                {sending ? (
                                                    <>
                                                        <Spinner size="sm" />
                                                        <span>Enviando...</span>
                                                    </>
                                                ) : (
                                                    <>
                                                        <FaPaperPlane />
                                                        <span>Enviar</span>
                                                    </>
                                                )}
                                            </button>
                                        </div>
                                    </>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            </section>
        </div>
    );
};

export default ComunidadConversacionPage;