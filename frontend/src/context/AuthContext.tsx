import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import { useNavigate, useLocation } from "react-router-dom";
import { toast } from "sonner";

interface User {
    id: string;
    email: string;
    full_name?: string;
    is_premium: boolean;
    premium_expiry?: string;
    refresh_tokens: number;
    last_news_refresh_date?: string;
    last_summary_refresh_date?: string;
    onboarding_completed: boolean;
    is_verified?: boolean;
    preferences?: Record<string, unknown>;

    // Plan & Trial
    plan_type?: string;
    trial_start_date?: string;
    trial_end_date?: string;
    deep_analysis_count?: number;

    // Account Metadata
    created_at?: string;
}

interface AuthContextType {
    user: User | null;
    isLoading: boolean; // Initial load (checking token)
    isLoggingIn: boolean; // Login action
    login: (email: string, password: string) => Promise<void>;
    register: (email: string, password: string, fullName: string) => Promise<void>;
    logout: () => void;
    refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<User | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [isLoggingIn, setIsLoggingIn] = useState(false);
    const navigate = useNavigate();
    const location = useLocation();

    const fetchUser = async () => {
        try {
            if (!localStorage.getItem("token")) {
                setUser(null);
                setIsLoading(false);
                return;
            }
            const userData = await api.auth.me();
            setUser(userData);
        } catch (error) {
            localStorage.removeItem("token");
            setUser(null);
        } finally {
            setIsLoading(false);
        }
    };

    useEffect(() => {
        fetchUser();
    }, []);

    const login = async (username: string, password: string) => {
        setIsLoggingIn(true);
        try {
            const data = await api.auth.login({ username, password });
            localStorage.setItem("token", data.access_token);
            if (data.refresh_token) localStorage.setItem("refresh_token", data.refresh_token);
            const userData = await api.auth.me();
            setUser(userData);
            toast.success("Welcome back!");
            navigate(userData.onboarding_completed ? "/dashboard" : "/onboarding");
        } catch (error: unknown) {
            const message = error instanceof Error ? error.message : "Login failed";
            toast.error(message);
            throw error;
        } finally {
            setIsLoggingIn(false);
        }
    };

    const register = async (email: string, password: string, fullName: string) => {
        setIsLoggingIn(true);
        try {
            const created = await api.auth.signup({ email, password, full_name: fullName });
            // The server sends the verification e-mail during sign-up; say where it went.
            if (created && created.is_verified === false) {
                toast.success(`Account created. We sent a verification link to ${created.email}.`);
            }
            // Auto login after signup
            await login(email, password);
        } catch (error: unknown) {
            console.error("Registration flow failed:", error);
            const message = error instanceof Error ? error.message : "Registration failed";
            toast.error(message);
            throw error;
        } finally {
            setIsLoggingIn(false);
        }
    };

    const logout = () => {
        localStorage.removeItem("token");
        localStorage.removeItem("refresh_token");
        localStorage.removeItem("daily_briefing_summary");
        localStorage.removeItem("cached_feed");
        localStorage.removeItem("has_onboarded");
        setUser(null);
        toast.success("Logged out successfully");
        navigate("/login");
    };

    const refreshProfile = useCallback(async () => {
        try {
            if (!localStorage.getItem("token")) return;
            const userData = await api.auth.me();
            setUser(userData);
        } catch (error) {
            // Silently fail — don't clear token on profile refresh failure
            console.error("Failed to refresh profile:", error);
        }
    }, []);

    return (
        <AuthContext.Provider value={{ user, isLoading, isLoggingIn, login, register, logout, refreshProfile }}>
            {children}
        </AuthContext.Provider>
    );
}

export function useAuth() {
    const context = useContext(AuthContext);
    if (context === undefined) {
        throw new Error("useAuth must be used within an AuthProvider");
    }
    return context;
}
