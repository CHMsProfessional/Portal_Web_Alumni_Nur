import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";
import AuthService from "../alumni/AuthService";
import { resolveEnvUrl } from "../../utils/runtimeUrls";

type RetryableRequest = InternalAxiosRequestConfig & { _retry?: boolean };

export function createPortalApi(url: string) {
    const api = axios.create({ baseURL: resolveEnvUrl(url), timeout: 10000 });
    api.interceptors.request.use(config => {
        const token = AuthService.getAccessToken();
        if (token) config.headers.set("Authorization", `Bearer ${token}`);
        return config;
    });
    api.interceptors.response.use(response => response, async (error: AxiosError) => {
        const config: RetryableRequest | undefined = error.config;
        const access = AuthService.getAccessToken();
        if (!config || config._retry || error.response?.status !== 401 || !access ||
            config.headers.get("Authorization") !== `Bearer ${access}`) {
            throw error;
        }
        config._retry = true;
        const renewed = await AuthService.refreshSession();
        if (!renewed || AuthService.getAccessToken() !== renewed) throw error;
        return api(config);
    });
    return api;
}
