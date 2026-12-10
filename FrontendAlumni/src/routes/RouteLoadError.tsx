import { useEffect } from "react";
import { isRouteErrorResponse, useRouteError } from "react-router-dom";

const entrySelector = 'script[type="module"][src]';

export default function RouteLoadError({ notFound = false }: { notFound?: boolean }) {
    const error = useRouteError();
    const missingPage = notFound || (isRouteErrorResponse(error) && error.status === 404);

    useEffect(() => {
        const currentEntry = document.querySelector(entrySelector)?.getAttribute("src");
        if (missingPage || !currentEntry) return;

        const controller = new AbortController();
        const checkVersion = async () => {
            try {
                const response = await fetch("/index.html", { cache: "no-store", signal: controller.signal });
                if (!response.ok) return;
                const html = new DOMParser().parseFromString(await response.text(), "text/html");
                const latestEntry = html.querySelector(entrySelector)?.getAttribute("src");
                if (!controller.signal.aborted && latestEntry && latestEntry !== currentEntry) {
                    window.location.reload();
                }
            } catch {
                // El botón de recarga sigue disponible cuando vuelve la conexión.
            }
        };
        void checkVersion();
        return () => controller.abort();
    }, [missingPage]);

    return (
        <main className="container py-5">
            <h1>{missingPage ? "Página no encontrada" : "No se pudo cargar la página"}</h1>
            {missingPage ? <a href="/">Volver al inicio</a> :
                <button type="button" className="btn btn-primary mt-3" onClick={() => window.location.reload()}>
                    Volver a cargar
                </button>}
        </main>
    );
}
