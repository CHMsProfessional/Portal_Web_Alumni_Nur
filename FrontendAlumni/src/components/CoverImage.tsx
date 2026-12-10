import { useEffect, useState, type ImgHTMLAttributes } from "react";
import api from "../services/Interceptors/interceptorsApiContent";
import { contentMediaSrc } from "../utils/media";

type Category = "noticias" | "comunidades" | "cursos" | "eventos" | "documentos" | "conversaciones";

type Props = Omit<ImgHTMLAttributes<HTMLImageElement>, "src"> & {
    category: Category;
    src?: string | null;
};

function isPrivateCover(source: string) {
    if (!source) return false;
    try {
        const url = new URL(source, window.location.href);
        const media = new URL(contentMediaSrc("/media/"), window.location.href);
        return url.origin === media.origin && ["noticias/", "conversaciones/"].some(folder => url.pathname.startsWith(media.pathname + folder))
            && url.searchParams.get("privada") === "1";
    } catch {
        return false;
    }
}

export default function CoverImage({ category, src, alt, ...attributes }: Props) {
    const fallback = `/portadas/${category}.webp`;
    const source = src === "/placeholder-comunidad.png" ? "" : contentMediaSrc(src);
    const privateSource = isPrivateCover(source) ? source : "";
    const [loaded, setLoaded] = useState({ source: "", url: "" });
    const [broken, setBroken] = useState("");

    useEffect(() => {
        if (!privateSource) return;
        const controller = new AbortController();
        let objectUrl = "";
        api.get<Blob>(privateSource, { responseType: "blob", signal: controller.signal })
            .then(({ data }) => {
                if (controller.signal.aborted) return;
                objectUrl = URL.createObjectURL(data);
                setLoaded({ source: privateSource, url: objectUrl });
            })
            .catch(() => { /* La portada de la sección sigue visible. */ });
        return () => {
            controller.abort();
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        };
    }, [privateSource]);

    const photo = privateSource ? (loaded.source === privateSource ? loaded.url : "") : source;
    const showPhoto = Boolean(photo && photo !== broken);
    return <img {...attributes} src={showPhoto ? photo : fallback}
        alt={showPhoto ? alt : ""} onError={() => { if (showPhoto) setBroken(photo); }} />;
}
