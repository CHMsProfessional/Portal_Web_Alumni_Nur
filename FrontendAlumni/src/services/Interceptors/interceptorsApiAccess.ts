import { createPortalApi } from "./createPortalApi";

export const api = createPortalApi(import.meta.env.VITE_API_ACCESS_URL);
export default api;
