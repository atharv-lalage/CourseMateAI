import React, { createContext, useContext, useEffect, useRef } from "react";
import { applyChoice, preferenceKey, readChoice, isLive } from "./analytics.js";
import "./analytics.css";

const Preferences = createContext(null);

export function AnalyticsSettings() {
  const dialog = useContext(Preferences);
  return dialog && <button type="button" className="analytics-settings"
    onClick={() => dialog.current.showModal()}>Analytics settings</button>;
}

export default function Analytics({ children }) {
  const dialog = useRef(null);
  useEffect(() => {
    function sync() {
      const choice = readChoice();
      applyChoice(choice);
      if (choice) dialog.current.close();
      else if (isLive() && !dialog.current.open) dialog.current.showModal();
    }
    function changed(event) {
      if (!event.key || event.key === preferenceKey) sync();
    }
    sync();
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);

  function choose(choice) {
    try { localStorage.setItem(preferenceKey, choice); } catch { /* This visit only */ }
    applyChoice(choice);
    dialog.current.close();
  }

  return <Preferences.Provider value={dialog}>
    {children}
    <dialog className="analytics-dialog" ref={dialog} aria-labelledby="analytics-heading">
      <h2 id="analytics-heading">Allow analytics cookies?</h2>
      {!isLive() && <p>Preview only. Analytics is disabled on this site.</p>}
      <p>CourseMate uses optional Google Analytics cookies to count visitors and see which sites
        send people here. We leave your PDFs, chats and account details out of these reports.</p>
      <p>You can change your choice in Analytics settings on the sign-in page or in the sidebar.{" "}
        <a href="https://policies.google.com/technologies/partner-sites" target="_blank"
          rel="noopener noreferrer">How Google uses data</a></p>
      <div>
        <button type="button" onClick={() => choose("deny")}>No thanks</button>
        <button type="button" onClick={() => choose("allow")}>Allow analytics</button>
      </div>
    </dialog>
  </Preferences.Provider>;
}
