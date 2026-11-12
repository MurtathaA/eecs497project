import React, { useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter } from "react-router-dom";
import App from "./App.jsx";
import PrototypeApp from "./PrototypeApp.jsx";
import { StoreProvider } from "./state/Store.jsx";
import "./styles.css";

const subscribe = (callback) => { window.addEventListener("hashchange", callback); return () => window.removeEventListener("hashchange", callback); };
function Root() {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  const demo = import.meta.env.DEV && /^#\/demo(?:\/|$)/.test(hash);
  return <HashRouter key={demo ? "demo" : "app"} basename={demo ? "/demo" : "/"}>
    {demo ? <StoreProvider><div className="notice demo-banner">Local development demo · Fictional browser data. <a href="#/login">Return to sign in</a></div><PrototypeApp /></StoreProvider> : <App />}
  </HashRouter>;
}
createRoot(document.getElementById("root")).render(<React.StrictMode><Root /></React.StrictMode>);
