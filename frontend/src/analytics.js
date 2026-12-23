const id = "G-4QC9VM3TQM";
const origin = "https://coursemate-ai-lm9h.onrender.com";
export const preferenceKey = "coursemate.analytics.v1";
export const isLive = () => window.location.origin === origin;

export function readChoice() {
  try {
    const value = localStorage.getItem(preferenceKey);
    return ["allow", "deny"].includes(value) ? value : null;
  } catch {
    return null;
  }
}

// Keep one page view per document, including under React StrictMode.
let started = false;
export function applyChoice(choice) {
  if (!isLive()) return;
  const allowed = choice === "allow";
  window["ga-disable-" + id] = !allowed;
  if (!allowed) {
    for (const name of ["_ga", "_ga_" + id.slice(2)]) {
      document.cookie = name + "=; Max-Age=0; Path=/; Secure";
    }
    return;
  }
  if (started) return;
  started = true;
  window.dataLayer ||= [];
  function gtag() { window.dataLayer.push(arguments); }
  gtag("js", new Date());
  // Never use the current URL, query string, document title or account as event data.
  let referrer = "";
  try {
    const source = new URL(document.referrer);
    if (source.protocol === "https:" && source.origin !== origin) referrer = source.origin + "/";
  } catch { /* Direct visit */ }
  // Let the Google tag send its own page view. A separate event doubled live counts.
  gtag("config", id, {
    page_location: origin + "/",
    page_title: "CourseMate AI",
    page_referrer: referrer,
    cookie_domain: "none",
    allow_google_signals: false,
    allow_ad_personalization_signals: false,
  });
  const tag = document.createElement("script");
  tag.async = true;
  tag.referrerPolicy = "no-referrer";
  tag.src = "https://www.googletagmanager.com/gtag/js?id=" + id;
  document.head.appendChild(tag);
}
