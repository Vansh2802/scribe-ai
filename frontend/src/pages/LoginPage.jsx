import { useState } from "react";
import { login, register } from "../api.js";

const MIN_PASSWORD = 8; // must match backend config.PASSWORD_MIN_LEN

/** Log in, or create an account. Calls onLoggedIn(user) on success. */
export default function LoginPage({ onLoggedIn }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const isNew = mode === "register";

  async function submit(e) {
    e.preventDefault();
    if (isNew && password.length < MIN_PASSWORD) {
      setError(`Password must be at least ${MIN_PASSWORD} characters.`);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { user } = await (isNew ? register : login)(email, password);
      onLoggedIn(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function switchMode(next) {
    setMode(next);
    setError("");
  }

  return (
    <section className="card login">
      <div className="segmented">
        <button type="button" className={!isNew ? "active" : ""} onClick={() => switchMode("login")}>
          Log in
        </button>
        <button type="button" className={isNew ? "active" : ""} onClick={() => switchMode("register")}>
          Create account
        </button>
      </div>
      <form onSubmit={submit}>
        <label>
          Email
          <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete={isNew ? "new-password" : "current-password"}
            required
            minLength={isNew ? MIN_PASSWORD : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {isNew && <p className="muted small">At least {MIN_PASSWORD} characters. Your styles are private to your account.</p>}
        <button className="btn primary" disabled={busy}>
          {busy ? "Please wait…" : isNew ? "Create account" : "Log in"}
        </button>
      </form>
      {error && <div className="alert error">{error}</div>}
    </section>
  );
}
