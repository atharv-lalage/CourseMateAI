import { test } from "node:test";
import assert from "node:assert/strict";
import { applyChoice, readChoice } from "../src/analytics.js";

test("visitor tracking requires consent on the production origin", () => {
  const scripts = [];
  const cookies = [];
  globalThis.window = { location: { origin: "http://localhost:5173" } };
  globalThis.document = {
    referrer: "https://www.linkedin.com/profile/private?email=private",
    title: "private.pdf",
    createElement: () => ({}),
    head: { appendChild: tag => scripts.push(tag) },
    set cookie(value) { cookies.push(value); },
  };
  applyChoice("allow");
  assert.equal(scripts.length, 0);
  window.location.origin = "https://coursemate-ai-lm9h.onrender.com";
  window.location.search = "?token=private";
  assert.equal(readChoice(), null);
  applyChoice(null);
  applyChoice("deny");
  assert.equal(window.dataLayer, undefined);
  assert.equal(scripts.length, 0);
  applyChoice("allow");
  applyChoice("allow");
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].src, "https://www.googletagmanager.com/gtag/js?id=G-4QC9VM3TQM");
  const [, config] = window.dataLayer;
  assert.equal(config[0], "config");
  assert.equal(config[1], "G-4QC9VM3TQM");
  assert.equal(config[2].page_referrer, "https://www.linkedin.com/");
  assert.equal(config[2].send_page_view, undefined);
  assert.equal(window.dataLayer.length, 2);
  assert.doesNotMatch(JSON.stringify(window.dataLayer), /private/);
  cookies.length = 0;
  applyChoice("deny");
  assert.equal(window["ga-disable-G-4QC9VM3TQM"], true);
  assert.equal(cookies.length, 2);
  assert.ok(cookies.every(cookie => cookie.includes("Max-Age=0")));
});
