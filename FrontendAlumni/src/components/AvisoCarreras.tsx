import { useEffect, useState } from "react";
import Select from "react-select";
import { useLocation } from "react-router-dom";
import { CarreraService } from "../services/alumni/CarreraService";
import type { Carrera } from "../models/Carrera/Carrera";

export type ResultadoCorreo = { enviados: number; fallidos: number } | { sin_confirmar: true };

export function ResultadoAviso() {
    const { state } = useLocation();
    const aviso: ResultadoCorreo | undefined = state?.notificacion;
    if (!aviso) return null;
    const pendiente = "sin_confirmar" in aviso;
    const texto = pendiente ? "No se pudo confirmar el resultado del correo."
        : aviso.fallidos ? `El servidor de correo aceptó ${aviso.enviados}. Envíos sin confirmar: ${aviso.fallidos}.`
        : aviso.enviados ? `El servidor de correo aceptó ${aviso.enviados} ${aviso.enviados === 1 ? "aviso" : "avisos"}.`
        : "No había destinatarios activos con correo para la selección.";
    return <p role="status" className={`alert ${pendiente || ("fallidos" in aviso && aviso.fallidos) ? "alert-warning" : "alert-info"}`}>Publicación guardada. {texto}</p>;
}

export function AvisoCarreras({ seleccion, cambiar, notificar, marcar, habilitado, comunidad = false }: {
    seleccion: number[]; cambiar: (ids: number[]) => void; notificar: boolean;
    marcar: (valor: boolean) => void; habilitado: boolean; comunidad?: boolean;
}) {
    const [lista, setLista] = useState<Carrera[]>([]);
    const [error, setError] = useState(false);
    useEffect(() => {
        let activo = true;
        CarreraService.list().then(c => { if (activo) setLista(c); })
            .catch(() => { if (activo) setError(true); });
        return () => { activo = false; };
    }, []);
    const opciones = lista.filter(c => c.activo !== false || seleccion.includes(c.id)).map(c => ({value: c.id, label: c.nombre}));
    return <fieldset className="mb-3">
        <label className="form-label" htmlFor="carreras-aviso">Carreras destinatarias del correo</label>
        <Select inputId="carreras-aviso" isMulti options={opciones}
            value={opciones.filter(c => seleccion.includes(c.value))}
            onChange={items => cambiar(items.map(c => c.value))}
            placeholder="Selecciona las carreras" noOptionsMessage={() => "No hay carreras disponibles"} />
        {error && <p role="alert">No se pudo cargar el catálogo de carreras.</p>}
        <label className="mt-2 d-flex align-items-center gap-2">
            <input type="checkbox" style={{width:"auto"}} checked={notificar && habilitado && !!seleccion.length}
                disabled={!habilitado || !seleccion.length} onChange={e => marcar(e.target.checked)} />
            Enviar aviso a las carreras seleccionadas
        </label>
        {comunidad && <small>Solo recibirán el aviso los miembros de esta comunidad que pertenezcan a esas carreras.</small>}
        {!habilitado && <small>El envío se habilita cuando la publicación está vigente.</small>}
    </fieldset>;
}
