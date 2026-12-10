import axios from "axios";
import { getErrorMessage } from "../../utils/errors";
import { FormEvent, useLayoutEffect, useMemo, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import "animate.css";
import {
    FaArrowRightToBracket,
    FaEye,
    FaEyeSlash,
    FaGraduationCap,
    FaLock,
    FaShieldHalved,
    FaUser,
    FaUserTie,
} from "react-icons/fa6";

import "./LoginForm.css";
import { Routes } from "../../routes/CONSTANTS";
import { AuthService } from "../../services/alumni/AuthService";

function juryLogin() {
    const fields = new URLSearchParams(window.location.hash.slice(1));
    const username = fields.get("jurado") || "";
    const password = fields.get("clave") || "";
    if (!/^Jurado[1-3](admin)?$/.test(username) || !password || password.length > 128) return null;
    return { username, password };
}

const getLoginErrorMessage = (error: unknown): string =>
    axios.isAxiosError(error) && error.response?.status === 401
        ? "El usuario o la contraseña son incorrectos."
        : getErrorMessage(error);

const LoginForm = () => {
    const navigate = useNavigate();

    const [invite, setInvite] = useState(juryLogin);
    const [username, setUsername] = useState(invite?.username ?? "");
    const [password, setPassword] = useState(invite?.password ?? "");
    useLayoutEffect(() => {
        const readInvite = () => {
            const next = juryLogin();
            if (!next) return;
            window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
            setInvite(next);
            setUsername(next.username);
            setPassword(next.password);
        };
        readInvite();
        window.addEventListener("hashchange", readInvite);
        return () => window.removeEventListener("hashchange", readInvite);
    }, []);
    const [showPassword, setShowPassword] = useState(false);
    const [error, setError] = useState("");
    const [isSubmitting, setIsSubmitting] = useState(false);

    const isAuthenticated = AuthService.isAuthenticated();

    const canSubmit = useMemo(() => {
        return (
            username.trim().length > 0 &&
            password.length > 0 &&
            !isSubmitting
        );
    }, [username, password, isSubmitting]);

    const handleSubmit = async (e: FormEvent<HTMLFormElement>): Promise<void> => {
        e.preventDefault();

        if (!canSubmit) {
            return;
        }

        setError("");
        setIsSubmitting(true);

        try {
            await AuthService.login({
                username: username.trim(),
                password,
            });

            navigate(Routes.HOME, { replace: true });
        } catch (err: unknown) {
            setError(getLoginErrorMessage(err));
        } finally {
            setIsSubmitting(false);
        }
    };

    if (isAuthenticated && !invite) {
        return <Navigate to={Routes.HOME} replace />;
    }

    return (
        <div className="nur-login-page">
            <div className="nur-login-page__bg" />
            <div className="nur-login-page__overlay" />

            <div className="container nur-login-page__container">
                <div className="row justify-content-center align-items-center g-4">
                    <div className="col-xl-10">
                        <div className="nur-login-shell animate__animated animate__fadeIn">
                            <div className="row g-0">
                                <div className="col-lg-6 order-2 order-lg-1">
                                    <section className="nur-login-hero">
                                        <div className="nur-login-hero__badge">
                                            <FaGraduationCap />
                                            <span>Universidad NUR</span>
                                        </div>

                                        <h1 className="nur-login-hero__title">
                                            Portal Alumni
                                        </h1>

                                        <p className="nur-login-hero__text">
                                            Accede al ecosistema institucional para egresados:
                                            comunidad, cursos, eventos, noticias, documentos y
                                            servicios alumni dentro de una experiencia unificada.
                                        </p>

                                        <div className="nur-login-hero__features">
                                            <div className="nur-login-hero__feature">
                                                <span className="nur-login-hero__featureIcon">
                                                    <FaShieldHalved />
                                                </span>
                                                <div>
                                                    <strong>Acceso seguro</strong>
                                                    <p>
                                                        Inicia sesión con tu cuenta Alumni para ver tus cursos y comunidades.
                                                    </p>
                                                </div>
                                            </div>

                                            <div className="nur-login-hero__feature">
                                                <span className="nur-login-hero__featureIcon">
                                                    <FaUserTie />
                                                </span>
                                                <div>
                                                    <strong>Acceso administrado</strong>
                                                    <p>
                                                        Las cuentas no se registran públicamente; son
                                                        gestionadas por administración.
                                                    </p>
                                                </div>
                                            </div>

                                        </div>
                                    </section>
                                </div>

                                <div className="col-lg-6 order-1 order-lg-2">
                                    <section className="nur-login-cardWrap">
                                        <div className="nur-login-card">
                                            <div className="nur-login-card__header">
                                                <span className="nur-login-card__eyebrow">
                                                    Ingreso institucional
                                                </span>
                                                <h2 className="nur-login-card__title">
                                                    Bienvenido de vuelta
                                                </h2>
                                                <p className="nur-login-card__subtitle">
                                                    Inicia sesión para acceder a tu portal Alumni NUR.
                                                </p>
                                            </div>

                                            <form onSubmit={handleSubmit} className="nur-login-form">
                                                <div className="nur-login-form__group">
                                                    <label htmlFor="username" className="nur-label">
                                                        Usuario
                                                    </label>

                                                    <div className="nur-login-inputWrap">
                                                        <span className="nur-login-inputWrap__icon">
                                                            <FaUser />
                                                        </span>
                                                        <input
                                                            id="username"
                                                            type="text"
                                                            name="username"
                                                            className="form-control nur-login-input"
                                                            value={username}
                                                            onChange={(e) => {
                                                                setUsername(e.target.value);
                                                                setError("");
                                                            }}
                                                            placeholder="Ingresa tu nombre de usuario"
                                                            required
                                                            disabled={isSubmitting}
                                                            autoComplete="username"
                                                        />
                                                    </div>
                                                </div>

                                                <div className="nur-login-form__group">
                                                    <label htmlFor="password" className="nur-label">
                                                        Contraseña
                                                    </label>

                                                    <div className="nur-login-inputWrap">
                                                        <span className="nur-login-inputWrap__icon">
                                                            <FaLock />
                                                        </span>

                                                        <input
                                                            id="password"
                                                            type={showPassword ? "text" : "password"}
                                                            name="password"
                                                            className="form-control nur-login-input nur-login-input--password"
                                                            value={password}
                                                            onChange={(e) => {
                                                                setPassword(e.target.value);
                                                                setError("");
                                                            }}
                                                            placeholder="Ingresa tu contraseña"
                                                            required
                                                            disabled={isSubmitting}
                                                            autoComplete="current-password"
                                                        />

                                                        <button
                                                            type="button"
                                                            className="nur-login-inputWrap__toggle"
                                                            onClick={() => setShowPassword((prev) => !prev)}
                                                            disabled={isSubmitting}
                                                            aria-label={
                                                                showPassword
                                                                    ? "Ocultar contraseña"
                                                                    : "Mostrar contraseña"
                                                            }
                                                        >
                                                            {showPassword ? <FaEyeSlash /> : <FaEye />}
                                                        </button>
                                                    </div>
                                                </div>

                                                {error ? (
                                                    <div className="nur-alert nur-alert--danger" role="alert">
                                                        <div>
                                                            <strong>Acceso no completado.</strong>
                                                            <p className="mb-0 mt-1">{error}</p>
                                                        </div>
                                                    </div>
                                                ) : null}

                                                <button
                                                    type="submit"
                                                    className="nur-btn nur-btn--primary nur-login-submit"
                                                    disabled={!canSubmit}
                                                >
                                                    <FaArrowRightToBracket />
                                                    <span>
                                                        {isSubmitting ? "Ingresando..." : "Iniciar sesión"}
                                                    </span>
                                                </button>

                                                <div className="nur-login-card__footer">
                                                    <p className="mb-0">¿Necesitas acceso al portal?</p>
                                                    <span className="nur-login-access-note">
                                                        Contacta con la administración de la universidad
                                                        para la creación o habilitación de tu cuenta Alumni.
                                                    </span>
                                                </div>
                                            </form>
                                        </div>
                                    </section>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    );
};

export default LoginForm;
