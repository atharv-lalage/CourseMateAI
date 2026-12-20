import { useEffect, useState } from "react";
import App from "./App";
import { request } from "./api";

export default function Account() {
  const [account, setAccount] = useState(undefined);
  const [canRecover, setCanRecover] = useState(false);
  const [mode, setMode] = useState("login");
  const [challenge, setChallenge] = useState(false);
  const [notice, setNotice] = useState("");
  const register = mode === "register";
  const recovery = mode === "forgot";

  function switchMode(next) {
    setMode(next);
    setChallenge(false);
    setNotice("");
    setError("");
  }
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    function clearSession() {
      localStorage.removeItem("coursemateai.conversationId");
      localStorage.removeItem("notebot.conversationId");
      setAccount(null);
    }
    function sync(event) {
      if (event.key === "coursemateai.sessionChange") location.reload();
    }
    window.addEventListener("session-ended", clearSession);
    window.addEventListener("storage", sync);
    request("/health").then((res) => res.json()).then((body) => {
      if (active) setCanRecover(Boolean(body.email_recovery));
    }).catch(() => {});
    request("/auth/me").then((r) => r.json()).then((user) => {
      if (active) setAccount(user);
    }).catch((err) => {
      if (!active) return;
      setAccount(null);
      if (err.message !== "Sign in to continue.") setError("Could not reach CourseMate. Please retry.");
    });
    return () => {
      active = false;
      window.removeEventListener("session-ended", clearSession);
      window.removeEventListener("storage", sync);
    };
  }, []);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const response = await request(`/auth/${recovery && challenge ? "reset" : mode}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(fields),
      });
      const body = await response.json();
      if (body.challenge) {
        setChallenge(true);
        setNotice(recovery
          ? "If this email is verified, a reset code will arrive shortly. It expires in 15 minutes."
          : "Enter the code sent to your email within 15 minutes.");
        return;
      }
      if (body.reset) {
        switchMode("login");
        setNotice("Password updated. Sign in with your new password.");
        return;
      }
      switchMode("login");
      setAccount(body);
      localStorage.setItem("coursemateai.sessionChange", String(Date.now()));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    try {
      await request("/auth/logout", { method: "POST" });
      window.dispatchEvent(new Event("session-ended"));
      localStorage.setItem("coursemateai.sessionChange", String(Date.now()));
    } catch (err) {
      window.alert(err.message);
    }
  }

  if (account) return <App account={account} onLogout={logout} />;
  return <main className="account-page">
    <section className="account-card">
      <div className="brand"><div className="brand-mark">C</div><strong>CourseMate AI</strong></div>
      {account === undefined ? <p role="status">Checking your session…</p> :
        <form onSubmit={submit} key={mode}>
          <h1>{recovery ? "Reset your password" : register ? "Create your account" : "Welcome back"}</h1>
          <p>{recovery ? "Use the verified email on your account." : register ? "Use the invitation from your workspace host." : "Sign in to open your notes and study materials."}</p>
          <label>Email<input type="email" readOnly={challenge} name="email" autoComplete="username" required maxLength={254} /></label>
          {notice && <p role="status">{notice}</p>}
          {challenge && <label>Verification code<input autoComplete="one-time-code" name="code" required maxLength={64} /></label>}
          {(!recovery || challenge) && <label key="password">{recovery ? "New password (15 or more characters)" : "Password"}<input type="password" name="password" autoComplete={register || recovery ? "new-password" : "current-password"} minLength={15} maxLength={128} required /></label>}
          {register && <>
            <small>Use at least 15 characters. A passphrase works well.</small>
            <label>Invitation code<input type="password" autoComplete="off" name="invite" required maxLength={256} /></label>
          </>}
          {error && <div className="error" role="alert">{error}</div>}
          <button className="primary-button" disabled={busy}>{busy ? "Please wait…" : recovery ? (challenge ? "Reset password" : "Send reset code") : challenge ? "Verify email" : register ? "Create account" : "Sign in"}</button>
          <button type="button" className="account-switch" disabled={busy}
            onClick={() => switchMode(register || recovery || challenge ? "login" : "register")}>
            {register || recovery || challenge ? "Back to sign in" : "Have an invitation? Create an account"}
          </button>
          {canRecover && mode === "login" && !challenge && <button type="button" className="account-switch" disabled={busy}
            onClick={() => switchMode("forgot")}>Forgot password?</button>}
        </form>}
    </section>
  </main>;
}
