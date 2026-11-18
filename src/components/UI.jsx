import { cloneElement, useEffect, useId, useRef } from "react";
import { Link, useLocation } from "react-router-dom";

export function PageHeading({ eyebrow, title, children, actions }) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 tabIndex={-1}>{title}</h1>
        {children && <p className="page-description">{children}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}
export function Badge({ children }) {
  return (
    <span className={`badge badge-${String(children).toLowerCase()}`}>
      {children}
    </span>
  );
}
export function Field({ label, required, hint, children, className = "" }) {
  const id = useId();
  return (
    <div className={`field ${className}`}>
      <label htmlFor={id}>
        {label}
        {required && <span aria-hidden="true"> *</span>}
      </label>
      {cloneElement(children, {
        id,
        "aria-describedby": hint ? `${id}-hint` : undefined,
      })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}
export function EmptyState({ title, children, action }) {
  return (
    <div className="empty-state">
      <span className="empty-symbol" aria-hidden="true">
        —
      </span>
      <h2>{title}</h2>
      <p>{children}</p>
      {action}
    </div>
  );
}
export function FormError({ error }) {
  const ref = useRef(null);
  useEffect(() => {
    if (error) ref.current?.focus();
  }, [error]);
  return error ? (
    <div className="notice error" role="alert" tabIndex={-1} ref={ref}>
      {error}
    </div>
  ) : null;
}
export function BackLink({ to, children }) {
  return (
    <Link className="back-link" to={to}>
      ← {children}
    </Link>
  );
}
export function SkipLink() {
  return <a className="skip-link" href="#main-content" onClick={(event) => {
    event.preventDefault();
    const main = document.getElementById("main-content");
    main?.focus();
    main?.scrollIntoView();
  }}>Skip to main content</a>;
}
export function ConfirmDialog({
  title,
  children,
  onConfirm,
  onCancel,
  confirmLabel = "Confirm",
}) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      aria-labelledby="confirm-title"
    >
      <h2 id="confirm-title">{title}</h2>
      <div className="dialog-body">{children}</div>
      <div className="actions">
        <button type="button" onClick={onCancel} autoFocus>
          Keep current data
        </button>
        <button type="button" className="primary" onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
export function RouteFocus() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
    const focusHeading = () => {
      const heading = document.querySelector("main h1");
      heading?.focus();
      return Boolean(heading);
    };
    // API-backed routes may render a loading state before their heading exists.
    if (focusHeading()) return;
    const observer = new MutationObserver(() => {
      if (focusHeading()) observer.disconnect();
    });
    observer.observe(document.getElementById("root"), { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [pathname]);
  return null;
}
