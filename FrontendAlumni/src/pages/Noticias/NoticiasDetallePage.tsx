import CoverImage from "../../components/CoverImage";
import { getErrorMessage } from "../../utils/errors";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useNavigationType, useParams } from "react-router-dom";
import "animate.css";
import {
    FaArrowLeft,
    FaCalendarDays,
    FaLink,
    FaNewspaper,
    FaPeopleGroup,
    FaStar,
} from "react-icons/fa6";
import { FaEdit } from "react-icons/fa";

import "./NoticiasDetallePage.css";
import { Routes } from "../../routes/CONSTANTS";

import type { Noticia } from "../../models/Noticia/Noticia";
import { NoticiaService } from "../../services/alumni/NoticiaService";
import { AuthService } from "../../services/alumni/AuthService";

function NewsCover({ noticia }: { noticia: Noticia }) {
    const frame = useRef<HTMLElement>(null);
    useLayoutEffect(() => {
        const cover = frame.current;
        if (!cover) return;
        const navigation = document.querySelector(".nur-navbar");
        const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
        let request = 0;
        const update = () => {
            request = 0;
            const navHeight = navigation?.getBoundingClientRect().height ?? 0;
            cover.style.setProperty("--news-nav-height", navHeight + "px");
            const { bottom, height } = cover.getBoundingClientRect();
            const scale = Math.max(0, Math.min(1, (bottom - navHeight) / height));
            cover.style.setProperty("--photo-scale", String(reduceMotion.matches ? 1 : scale));
        };
        const schedule = () => { if (!request) request = requestAnimationFrame(update); };
        const observer = new ResizeObserver(schedule);
        observer.observe(cover);
        if (navigation) observer.observe(navigation);
        window.addEventListener("scroll", schedule, { passive: true });
        reduceMotion.addEventListener("change", schedule);
        update();
        return () => {
            observer.disconnect();
            cancelAnimationFrame(request);
            window.removeEventListener("scroll", schedule);
            reduceMotion.removeEventListener("change", schedule);
        };
    }, []);
    return (
        <figure ref={frame} className="noticia-detalle-cover">
            <CoverImage category="noticias" src={noticia.imagen} alt={noticia.titulo || "Portada de la noticia"} />
        </figure>
    );
}

const formatFecha = (value?: string | null): string => {
    if (!value) return "Sin fecha";
    try {
        return new Date(value).toLocaleString("es-BO", {
            year: "numeric",
            month: "long",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
        });
    } catch {
        return value;
    }
};

const sanitizeUrl = (value?: string | null): string | null => {
    const raw = value?.trim();
    if (!raw) return null;

    if (
        raw.startsWith("http://") ||
        raw.startsWith("https://") ||
        raw.startsWith("mailto:") ||
        raw.startsWith("tel:")
    ) {
        return raw;
    }

    return `https://${raw}`;
};


const NoticiasDetallePage = () => {
    const navigate = useNavigate();
    const params = useParams();

    const id = Number(params.id);
    const navigationType = useNavigationType();
    useLayoutEffect(() => {
        if (navigationType !== "POP") window.scrollTo({ top: 0, behavior: "instant" });
    }, [id, navigationType]);

    const [noticia, setNoticia] = useState<Noticia | null>(null);
    const [loading, setLoading] = useState<boolean>(true);
    const [error, setError] = useState<string>("");

    const isAdmin = AuthService.isAdmin();

    useEffect(() => {
        let mounted = true;

        const cargarNoticia = async (): Promise<void> => {
            if (!id || Number.isNaN(id)) {
                setError("No se pudo identificar la noticia solicitada.");
                setLoading(false);
                return;
            }

            try {
                setLoading(true);
                setError("");

                const data = await NoticiaService.get(id);

                if (!mounted) return;
                setNoticia(data ?? null);
            } catch (err) {
                console.error("Error cargando detalle de noticia:", err);
                if (!mounted) return;
                setError(getErrorMessage(err));
            } finally {
                if (mounted) {
                    setLoading(false);
                }
            }
        };

        void cargarNoticia();

        return () => {
            mounted = false;
        };
    }, [id]);

    const externalUrl = useMemo(
        () => sanitizeUrl(noticia?.boton_url),
        [noticia?.boton_url]
    );

    const hasExternalButton =
        (noticia?.tipo === "BOTON" || noticia?.tipo === "BOTON_EVENTO") &&
        !!externalUrl;

    const hasEventButton =
        (noticia?.tipo === "EVENTO" || noticia?.tipo === "BOTON_EVENTO") &&
        !!noticia?.evento;

    const publicationDateLabel = useMemo(() => {
        return formatFecha(noticia?.fecha_publicacion || noticia?.fecha_actualizacion);
    }, [noticia?.fecha_publicacion, noticia?.fecha_actualizacion]);

    const contentParagraphs = useMemo(() => {
        const raw = (noticia?.contenido || "").trim();
        if (!raw) {
            return [];
        }

        return raw
            .split("\n")
            .map((paragraph) => paragraph.trim())
            .filter((paragraph) => paragraph.length > 0);
    }, [noticia?.contenido]);

    const estadoVigencia = useMemo(() => {
        if (!noticia) return "No evaluado";
        if (!noticia.publicado) return "No publicada";

        const now = Date.now();
        const inicio = noticia.fecha_inicio_publicacion
            ? new Date(noticia.fecha_inicio_publicacion).getTime()
            : null;
        const fin = noticia.fecha_fin_publicacion
            ? new Date(noticia.fecha_fin_publicacion).getTime()
            : null;

        const vigente =
            (inicio === null || inicio <= now) &&
            (fin === null || fin >= now);

        return vigente ? "Vigente" : "Fuera de ventana";
    }, [
        noticia,
    ]);

    const handleBack = () => {
        if (window.history.length > 1) {
            navigate(-1);
            return;
        }

        if (noticia?.destino === "COMUNIDAD" && noticia.comunidad) {
            navigate(Routes.COMUNIDAD.HUB_PARAM(noticia.comunidad));
            return;
        }

        navigate("/");
    };

    const handleGoHub = () => {
        if (!noticia?.comunidad) return;
        navigate(Routes.COMUNIDAD.HUB_PARAM(noticia.comunidad));
    };

    const handleGoEvento = () => {
        if (!noticia?.evento) return;
        navigate(Routes.EVENTOS);
    };

    const handleOpenExternal = () => {
        if (!externalUrl) return;
        window.open(externalUrl, "_blank", "noopener,noreferrer");
    };

    if (loading) {
        return (
            <div className="noticia-detalle-page animate__animated animate__fadeIn">
                <div className="container py-5">
                    <div className="noticia-detalle-feedback">
                        <div className="spinner-border text-warning" role="status" />
                        <p className="mt-3 mb-0">Cargando noticia...</p>
                    </div>
                </div>
            </div>
        );
    }

    if (error || !noticia) {
        return (
            <div className="noticia-detalle-page animate__animated animate__fadeIn">
                <div className="container py-5">
                    <div className="noticia-detalle-alert noticia-detalle-alert--error">
                        <strong>No se pudo mostrar la noticia.</strong>
                        <p>{error || "La noticia solicitada no está disponible."}</p>

                        <div className="noticia-detalle-actions mt-3">
                            <button
                                type="button"
                                className="nur-btn nur-btn--ghost"
                                onClick={handleBack}
                            >
                                <FaArrowLeft />
                                <span>Volver</span>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        );
    }

    const editorialFields = [
        ["ID", noticia.id], ["Tipo", noticia.tipo_display || noticia.tipo], ["Destino", noticia.destino_display || noticia.destino],
        ["Publicado", noticia.publicado ? "Sí" : "No"], ["Vigencia", estadoVigencia], ["Destacada", noticia.destacado ? "Sí" : "No"],
        ["Orden", noticia.orden], ["Publicación", publicationDateLabel], ["Actualización", formatFecha(noticia.fecha_actualizacion)],
        ["Inicio de publicación", formatFecha(noticia.fecha_inicio_publicacion)], ["Fin de publicación", formatFecha(noticia.fecha_fin_publicacion)],
        ["Creado por", noticia.creado_por_id], ["Actualizado por", noticia.actualizado_por_id],
    ];

    return (
        <main className="noticia-detalle-page">
            <div className="container noticia-detalle-reader">
                <nav className="noticia-detalle-topbar" aria-label="Navegación de la noticia">
                    <button type="button" className="nur-btn nur-btn--ghost" onClick={handleBack}>
                        <FaArrowLeft aria-hidden="true" /> Volver
                    </button>
                    {isAdmin && noticia.id && (
                        <button type="button" className="nur-btn nur-btn--outline"
                            onClick={() => navigate(Routes.ADMIN.NOTICIAS.EDIT_PARAM(noticia.id!))}>
                            <FaEdit aria-hidden="true" /> Editar noticia
                        </button>
                    )}
                </nav>
                <article className="noticia-detalle-article">
                    <NewsCover noticia={noticia} />
                    <div className="noticia-detalle-copy">
                        <header>
                            <div className="noticia-detalle-kicker">
                                <span className="noticia-detalle-chip"><FaNewspaper aria-hidden="true" />Noticia</span>
                                {noticia.destacado && <span className="noticia-detalle-chip"><FaStar aria-hidden="true" />Destacada</span>}
                            </div>
                            <h1 className="noticia-detalle-title">{noticia.titulo || "Noticia institucional"}</h1>
                            <div className="noticia-detalle-meta">
                                <span><FaCalendarDays aria-hidden="true" />{publicationDateLabel}</span>
                                {noticia.comunidad_nombre && <span><FaPeopleGroup aria-hidden="true" />{noticia.comunidad_nombre}</span>}
                            </div>
                            {noticia.resumen?.trim() && <p className="noticia-detalle-summary">{noticia.resumen}</p>}
                        </header>
                        <div className="noticia-detalle-body">
                            {contentParagraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
                        </div>
                        {(hasExternalButton || hasEventButton || noticia.comunidad) && (
                            <div className="noticia-detalle-actions">
                                {hasExternalButton && <button type="button" className="nur-btn nur-btn--primary" onClick={handleOpenExternal}>
                                    <FaLink aria-hidden="true" />{noticia.boton_texto?.trim() || "Abrir enlace"}
                                </button>}
                                {hasEventButton && <button type="button" className="nur-btn nur-btn--outline" onClick={handleGoEvento}>
                                    <FaCalendarDays aria-hidden="true" />{noticia.evento_titulo?.trim() || "Ver evento"}
                                </button>}
                                {noticia.comunidad && <button type="button" className="nur-btn nur-btn--ghost" onClick={handleGoHub}>
                                    <FaPeopleGroup aria-hidden="true" />Ir a la comunidad
                                </button>}
                            </div>
                        )}
                    </div>
                </article>
                {isAdmin && (
                    <details className="noticia-detalle-editorial">
                        <summary>Panel administrativo</summary>
                        <dl>{editorialFields.map(([label, value]) => (
                            <div key={label}><dt>{label}</dt><dd>{value ?? "Sin registrar"}</dd></div>
                        ))}</dl>
                    </details>
                )}
            </div>
        </main>
    );
};

export default NoticiasDetallePage;
