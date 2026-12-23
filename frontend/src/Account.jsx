import { useEffect, useState } from "react";
import { AnalyticsSettings } from "./Analytics.jsx";
import { ArrowRight, BookOpen, Eye, EyeOff, KeyRound, LockKeyhole, Mail } from "lucide-react";
import tutor from "./tutor.svg";
import App from "./App";
import { request } from "./api";

export default function Account() {
  const [account, setAccount] = useState(undefined);
  const [inviteRequired, setInviteRequired] = useState(false);
  const [canRecover, setCanRecover] = useState(false);
  const [mode, setMode] = useState("login");
  const [challenge, setChallenge] = useState(false);
  const [notice, setNotice] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const register = mode === "register";
  const recovery = mode === "forgot";

  function switchMode(next) {
    setShowPassword(false);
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
      if (active) {
        setCanRecover(Boolean(body.email_recovery));
        setInviteRequired(Boolean(body.invite_required));
      }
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
        setShowPassword(false);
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
      sessionStorage.removeItem("coursemateai.view");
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
  const title = recovery ? "Reset your password" : challenge ? "Verify your email" : register ? "Create your account" : "Welcome back";
  const description = recovery ? "Use the verified email on your account."
    : challenge ? "One last step to finish signing up."
    : register ? (inviteRequired ? "Enter your invitation token to join." : "No token required for now.")
    : "Sign in to continue to your study workspace.";
  const action = recovery ? (challenge ? "Reset password" : "Send reset code")
    : challenge ? "Verify email" : register ? "Create account" : "Sign in";

  return (
    <main className="account-page">
      <div className="account-panel">
        <div className="account-intro">
          <div className="account-brand">
            <span><BookOpen size={23} aria-hidden="true" /></span>CourseMate AI
          </div>
          <div className="account-pitch">
            <h2>Study smarter<br />with your notes.</h2>
            <p>Ask questions, get summaries, and practice with flashcards and quizzes from your PDFs.</p>
          </div>
          <img src={tutor} alt="" width="360" height="246" />
        </div>
        <section className="account-card">
          {account === undefined ? <p role="status">Checking your session…</p> :
            <form onSubmit={submit} key={mode}>
              <h1>{title}</h1>
              <p>{description}</p>
              <div className="account-field">
                <label htmlFor="account-email">Email</label>
                <div className="account-input">
                  <Mail aria-hidden="true" />
                  <input id="account-email" type="email" placeholder="you@example.com" readOnly={challenge}
                    name="email" autoComplete="username" required maxLength={254} />
                </div>
              </div>
              {notice && <p role="status">{notice}</p>}
              {challenge && <div className="account-field">
                <label htmlFor="account-code">Verification code</label>
                <div className="account-input">
                  <KeyRound aria-hidden="true" />
                  <input id="account-code" autoComplete="one-time-code" name="code" required maxLength={64} />
                </div>
              </div>}
              {(!recovery || challenge) && <div className="account-field" key="password">
                <div className="account-label">
                  <label htmlFor="account-password">{recovery ? "New password" : "Password"}</label>
                  {canRecover && mode === "login" && !challenge &&
                    <button type="button" className="account-switch" disabled={busy}
                      onClick={() => switchMode("forgot")}>Forgot password?</button>}
                </div>
                <div className="account-input">
                  <LockKeyhole aria-hidden="true" />
                  <input id="account-password" type={showPassword ? "text" : "password"} name="password"
                    placeholder={register || recovery ? "8+ characters" : "Your password"}
                    autoComplete={register || recovery ? "new-password" : "current-password"}
                    aria-describedby={register || recovery ? "password-help" : undefined}
                    minLength={8} maxLength={128} required />
                  <button type="button" className="account-eye" aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword(value => !value)}>
                    {showPassword ? <EyeOff /> : <Eye />}
                  </button>
                </div>
                {(register || recovery) && <small id="password-help">Use at least 8 characters.</small>}
              </div>}
              {register && inviteRequired && <div className="account-field">
                <label htmlFor="account-invite">Invitation token</label>
                <div className="account-input">
                  <KeyRound aria-hidden="true" />
                  <input id="account-invite" type="password" autoComplete="off" name="invite" required maxLength={256} />
                </div>
              </div>}
              {error && <div className="error" role="alert">{error}</div>}
              <button className="account-submit" disabled={busy}>
                {busy ? "Please wait…" : action}
                {!busy && <ArrowRight size={20} aria-hidden="true" />}
              </button>
              <div className="account-footer">
                {!recovery && !challenge && (register ? "Already have an account?" : "New to CourseMate?")}{" "}
                <button type="button" className="account-switch" disabled={busy}
                  onClick={() => switchMode(register || recovery || challenge ? "login" : "register")}>
                  {recovery || challenge ? "Back to sign in" : register ? "Sign in" : "Create an account"}
                </button>
              </div>
            </form>}
          <AnalyticsSettings />
        </section>
      </div>
    </main>
  );
}
