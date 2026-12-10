import { createPortalApi } from "./createPortalApi";

export const api = createPortalApi(import.meta.env.VITE_API_CONTENT_URL);
export default api;
