// src/services/alumni/AuthService.ts

import axios from "axios";
import { jwtDecode } from "jwt-decode";
import { resolveEnvUrl } from "../../utils/runtimeUrls";
import type { AuthResponse } from "../../models/Auth/AuthResponse";
import type { LoginRequest } from "../../models/Auth/LoginRequest";

type SessionData = {
    accessToken: string | null;
    refreshToken: string | null;
    isAdmin: boolean;
    carreraId: number | null;
    carreraCodigo: string | null;
    carreraNombre: string | null;
};

type RefreshResponse = {
    access: string;
    refresh?: string;
};

export const AUTH_STATE_EVENT = "auth-state-changed";

const STORAGE_KEYS = {
    accessToken: "access_token",
    refreshToken: "refresh_token",
    isAdmin: "is_admin",
    carreraId: "carrera_id",
    carreraCodigo: "carrera_codigo",
    carreraNombre: "carrera_nombre",
    profileCache: "user_alumni_profile_completo",
} as const;

type Claims = { user_id: number | string; token_type: string; exp: number; is_admin?: boolean };
const authClient = axios.create({ baseURL: resolveEnvUrl(import.meta.env.VITE_API_ACCESS_URL), timeout: 10000 });
let pendingRefresh: { token: string; promise: Promise<string | null> } | undefined;

function readClaims(token: string | null, kind: "access" | "refresh"): Claims | null {
    if (!token) return null;
    try {
        const claims = jwtDecode<Claims>(token);
        return claims?.token_type === kind && Number.isFinite(claims.exp) && Number(claims.user_id) > 0 ? claims : null;
    } catch {
        return null;
    }
}

const getAccessClaims = () => readClaims(localStorage.getItem(STORAGE_KEYS.accessToken), "access");

const parseNumberOrNull = (value: string | null): number | null => {
    if (value === null || value.trim() === "") return null;
    const parsed = Number(value);
    return Number.isNaN(parsed) ? null : parsed;
};

const parseStringOrNull = (value: string | null): string | null => {
    if (value === null || value.trim() === "") return null;
    return value;
};

const notifyAuthStateChanged = (): void => {
    window.dispatchEvent(
        new CustomEvent(AUTH_STATE_EVENT, {
            detail: {
                isAuthenticated: AuthService.isAuthenticated(),
                isAdmin: AuthService.isAdmin(),
            },
        })
    );
};

export const AuthService = {
    async login(loginRequest: LoginRequest): Promise<AuthResponse> {
        const response = await authClient.post<AuthResponse>("token/", loginRequest);
        const auth = response.data;

        this.saveSession(auth);
        return auth;
    },

    getCurrentUserId(): number | null {
        const claims = getAccessClaims();
        return claims ? Number(claims.user_id) : null;
    },

    saveSession(auth: AuthResponse): void {
        localStorage.setItem(STORAGE_KEYS.accessToken, auth.access);
        localStorage.setItem(STORAGE_KEYS.refreshToken, auth.refresh);
        localStorage.setItem(STORAGE_KEYS.isAdmin, String(auth.is_admin));

        if (auth.carrera_id === null) {
            localStorage.removeItem(STORAGE_KEYS.carreraId);
        } else {
            localStorage.setItem(STORAGE_KEYS.carreraId, String(auth.carrera_id));
        }

        if (auth.carrera_codigo === null) {
            localStorage.removeItem(STORAGE_KEYS.carreraCodigo);
        } else {
            localStorage.setItem(STORAGE_KEYS.carreraCodigo, auth.carrera_codigo);
        }

        if (auth.carrera_nombre === null) {
            localStorage.removeItem(STORAGE_KEYS.carreraNombre);
        } else {
            localStorage.setItem(STORAGE_KEYS.carreraNombre, auth.carrera_nombre);
        }

        localStorage.removeItem(STORAGE_KEYS.profileCache);
        notifyAuthStateChanged();
    },

    getSession(): SessionData {
        return {
            accessToken: localStorage.getItem(STORAGE_KEYS.accessToken),
            refreshToken: localStorage.getItem(STORAGE_KEYS.refreshToken),
            isAdmin: this.isAdmin(),
            carreraId: parseNumberOrNull(localStorage.getItem(STORAGE_KEYS.carreraId)),
            carreraCodigo: parseStringOrNull(localStorage.getItem(STORAGE_KEYS.carreraCodigo)),
            carreraNombre: parseStringOrNull(localStorage.getItem(STORAGE_KEYS.carreraNombre)),
        };
    },

    getAccessToken(): string | null {
        return localStorage.getItem(STORAGE_KEYS.accessToken);
    },

    getRefreshToken(): string | null {
        return localStorage.getItem(STORAGE_KEYS.refreshToken);
    },

    getCarreraId(): number | null {
        return this.getSession().carreraId;
    },

    getCarreraCodigo(): string | null {
        return this.getSession().carreraCodigo;
    },

    getCarreraNombre(): string | null {
        return this.getSession().carreraNombre;
    },

    getAccessExpiry(): number {
        return (getAccessClaims()?.exp ?? 0) * 1000;
    },

    isAuthenticated(): boolean {
        return this.getAccessExpiry() > Date.now();
    },

    sessionStatus(): "authenticated" | "renew" | "anonymous" {
        if (this.isAuthenticated()) return "authenticated";
        const refresh = readClaims(this.getRefreshToken(), "refresh");
        return refresh && refresh.exp * 1000 > Date.now() ? "renew" : "anonymous";
    },

    isAdmin(): boolean {
        return getAccessClaims()?.is_admin === true;
    },

    updateTokens(access: string, refresh?: string | null): void {
        localStorage.setItem(STORAGE_KEYS.accessToken, access);

        if (refresh && refresh.trim()) {
            localStorage.setItem(STORAGE_KEYS.refreshToken, refresh);
        }

        notifyAuthStateChanged();
    },

    async refreshSession(): Promise<string | null> {
        const refresh = this.getRefreshToken();

        if (!refresh || (readClaims(refresh, "refresh")?.exp ?? 0) * 1000 <= Date.now()) {
            this.clearSession();
            return null;
        }
        if (pendingRefresh?.token === refresh) return pendingRefresh.promise;
        const renew = async () => {
            if (this.getRefreshToken() !== refresh) return null;
            try {
                const { data } = await authClient.post<RefreshResponse>("token/refresh/", { refresh });
                // Otra pestaña pudo cerrar o cambiar la sesión durante la petición.
                if (this.getRefreshToken() !== refresh) return null;
                this.updateTokens(data.access, data.refresh);
                return data.access;
            } catch {
                if (this.getRefreshToken() === refresh) this.clearSession();
                return null;
            }
        };
        const promise = navigator.locks ? navigator.locks.request("alumni-token-refresh", renew) : renew();
        pendingRefresh = { token: refresh, promise };
        try {
            return await promise;
        } finally {
            if (pendingRefresh?.promise === promise) pendingRefresh = undefined;
        }
    },

    clearSession(): void {
        localStorage.removeItem(STORAGE_KEYS.accessToken);
        localStorage.removeItem(STORAGE_KEYS.refreshToken);
        localStorage.removeItem(STORAGE_KEYS.isAdmin);
        localStorage.removeItem(STORAGE_KEYS.carreraId);
        localStorage.removeItem(STORAGE_KEYS.carreraCodigo);
        localStorage.removeItem(STORAGE_KEYS.carreraNombre);
        localStorage.removeItem(STORAGE_KEYS.profileCache);
        notifyAuthStateChanged();
    },
};

export default AuthService;
