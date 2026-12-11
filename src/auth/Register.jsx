import { useRef, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { SessionGate, useAuth } from "./Auth.jsx";
import { message } from "../api/resources.jsx";
import { Field, FormError, PageHeading } from "../components/UI.jsx";

const definitions = [
  ["display_name", "Name", "text", "name", 200],
  ["email", "Email", "email", "username", 320],
  ["password", "Password", "password", "new-password", 128],
  ["password_confirmation", "Confirm password", "password", "new-password", 128],
];

export default function Register() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const join = params.get("join");
  const destination = join ? `/join?code=${encodeURIComponent(join)}` : "/organizations";
  const [form, setForm] = useState({ display_name: "", email: "", password: "", password_confirmation: "" });
  const [showPassword, setShowPassword] = useState(false);
  const [fields, setFields] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  async function submit(event) {
    event.preventDefault();
    if (pending.current) return;
    const invalid = {};
    if (!form.display_name.trim()) invalid.display_name = "Enter your name.";
    if (!form.email.trim() || event.currentTarget.elements.email.validity.typeMismatch) invalid.email = "Enter a valid email address.";
    if (Array.from(form.password).length < 12) invalid.password = "Use a password with 12 to 128 characters.";
    if (!form.password_confirmation) invalid.password_confirmation = "Confirm your password.";
    else if (form.password_confirmation !== form.password) invalid.password_confirmation = "Passwords do not match.";
    setFields(invalid);
    setError("");
    if (Object.keys(invalid).length) { setError("Check the highlighted account fields."); return; }
    pending.current = true;
    setBusy(true);
    try {
      await auth.register(form);
      navigate(destination, { replace: true });
    } catch (failure) {
      setFields(failure.fields || {});
      setError(failure.code === "registration_unavailable" ? "Unable to create an account with these details. Try signing in or use a recovery code."
        : failure.code === "validation_error" ? "Check the highlighted account fields."
        : failure.status === 429 ? "Too many account creation attempts. Please wait before trying again."
        : message(failure));
    } finally {
      setForm((current) => ({ ...current, password: "", password_confirmation: "" }));
      setShowPassword(false);
      setBusy(false);
      pending.current = false;
    }
  }
  return <SessionGate>{auth.status === "authenticated" ? <Navigate to={destination} replace /> : <section className="panel login-panel">
    <PageHeading title="Create Account" eyebrow="VOLUNTEER DESK">Start coordinating your community.</PageHeading>
    <form onSubmit={submit} noValidate aria-busy={busy}>
      <FormError error={error} />
      {definitions.map(([key, label, type, autoComplete, maxLength]) => <Field key={key} label={label} required hint={fields[key] || (key === "password" ? "Use 12 to 128 characters. Spaces are allowed." : undefined)}>
        <input name={key} type={type === "password" && showPassword ? "text" : type} autoComplete={autoComplete} maxLength={maxLength} required disabled={busy} aria-invalid={Boolean(fields[key])} value={form[key]} onChange={(event) => {
          setForm({ ...form, [key]: event.target.value });
          setFields((current) => ({ ...current, [key]: undefined }));
        }} />
      </Field>)}
      <label className="password-visibility"><input type="checkbox" checked={showPassword} disabled={busy} onChange={(event) => setShowPassword(event.target.checked)} /> Show passwords</label>
      <button className="primary" disabled={busy}>{busy ? "Creating account…" : "Create Account"}</button>
    </form>
    <p>Already have an account? <Link to={join ? `/login?join=${encodeURIComponent(join)}` : "/login"}>Log in</Link></p>
  </section>}</SessionGate>;
}
