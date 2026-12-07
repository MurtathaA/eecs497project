import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { createApiClient } from "../api/client.js";

const Context = createContext(null);
export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: "loading", user: null });
  const generation = useRef(0);
  const initial = useRef(null);
  const [client] = useState(() => createApiClient({ onUnauthorized: () => {
    generation.current += 1;
    setState({ status: "anonymous", user: null });
  } }));
  async function restore() {
    const version = ++generation.current;
    setState({ status: "loading", user: null });
    try {
      const { user } = await client.currentUser();
      if (version === generation.current) setState({ status: "authenticated", user });
    } catch (error) {
      if (version === generation.current) setState({ status: error.status === 401 ? "anonymous" : "error", user: null });
    }
  }
  useEffect(() => { initial.current ??= restore(); }, []);
  async function login(email, password) {
    const { user } = await client.login(email, password);
    generation.current += 1;
    setState({ status: "authenticated", user });
  }
  async function logout() {
    await client.logout();
    generation.current += 1;
    setState({ status: "anonymous", user: null });
  }
  async function register(fields) {
    const { user } = await client.register(fields);
    generation.current += 1;
    setState({ status: "authenticated", user });
  }
  return <Context.Provider value={{ ...state, client, restore, login, logout, register }}>{children}</Context.Provider>;
}
export const useAuth = () => useContext(Context);
export function SessionGate({ children }) {
  const auth = useAuth();
  if (auth.status === "loading") return <p role="status">Checking your session…</p>;
  if (auth.status === "error") return <div className="notice error" role="alert">Unable to reach the sign-in service. <button onClick={auth.restore}>Try again</button></div>;
  return children;
}
export function ProtectedRoute() {
  const auth = useAuth();
  const location = useLocation();
  return <SessionGate>{auth.status === "authenticated" ? <Outlet /> : <Navigate to="/login" state={{ from: location.pathname }} replace />}</SessionGate>;
}
