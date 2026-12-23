import React from "react";
import { createRoot } from "react-dom/client";
import Account from "./Account";
import Analytics from "./Analytics.jsx";
import "./styles.css";
import "./chat.css";
import "./summary.css";
import "./flashcards.css";
import "./quiz.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Analytics><Account /></Analytics>
  </React.StrictMode>,
);
