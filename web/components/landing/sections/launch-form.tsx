"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { LINKS } from "../content";
import { track } from "../motion";
import { Arrow } from "../primitives";

type State =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "ok" }
  | { kind: "invalid"; message: string }
  | { kind: "closed" }
  | { kind: "error"; message: string };

// Deliberately modest: the server is the authority, this only catches obvious slips.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/**
 * Launch-list signup. Every outcome is reported; a failed request never looks
 * like a success, and nothing is stored unless the server says so.
 */
export function LaunchForm() {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [email, setEmail] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const statusId = `${id}-status`;
  const hintId = `${id}-hint`;

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (state.kind === "sending") return;
    const value = email.trim();
    const website = (new FormData(e.currentTarget).get("website") as string) || "";
    if (!value) {
      setState({ kind: "invalid", message: "Enter your email address first." });
      input.current?.focus();
      return;
    }
    if (!EMAIL.test(value) || value.length > 254) {
      setState({ kind: "invalid", message: "That doesn't look like an email address." });
      input.current?.focus();
      return;
    }
    setState({ kind: "sending" });
    try {
      const res = await fetch("/api/launch/signups", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: value, source: "landing", website }),
      });
      if (res.status === 200 || res.status === 201) {
        const data = await res.json().catch(() => null);
        if (data?.status === "ok") {
          setState({ kind: "ok" });
          track("signup_ok");
          return;
        }
        throw new Error("unexpected response");
      }
      if (res.status === 422) {
        setState({ kind: "invalid", message: "That doesn't look like an email address." });
        input.current?.focus();
      } else if (res.status === 429) {
        setState({ kind: "error", message: "Too many attempts. Please try again in a few minutes." });
      } else if (res.status === 503) {
        setState({ kind: "closed" });
      } else {
        throw new Error(`status ${res.status}`);
      }
    } catch {
      setState({
        kind: "error",
        message: "We couldn't save that. Nothing was stored. Please try again, or follow the project on GitHub.",
      });
    }
  }

  if (state.kind === "ok") {
    return (
      <div className="cd-lf cd-lf--done" role="status">
        <svg width="44" height="44" viewBox="0 0 44 44" fill="none" aria-hidden="true">
          <circle cx="22" cy="22" r="20.5" fill="#D4FF45" stroke="#151515" strokeWidth="2" />
          <path className="cd-lf__tick" pathLength="1" d="m13 22.5 6.2 6L31 16" stroke="#151515" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <p className="cd-lf__ok">You&rsquo;re on the list. If this address was already on it, nothing changed.</p>
        <p className="cd-lf__hint">One email at launch. No tracking pixels. Unsubscribe by replying.</p>
      </div>
    );
  }

  const invalid = state.kind === "invalid";
  const sending = state.kind === "sending";

  return (
    <form className="cd-lf" onSubmit={onSubmit} noValidate>
      <label className="cd-label cd-lf__label" htmlFor={`${id}-email`}>
        Email address
      </label>
      <div className="cd-lf__row" data-invalid={invalid || undefined}>
        <input
          ref={input}
          id={`${id}-email`}
          name="email"
          type="email"
          inputMode="email"
          autoComplete="email"
          autoCapitalize="off"
          spellCheck={false}
          placeholder="you@yourchannel.com"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (state.kind !== "idle") setState({ kind: "idle" });
          }}
          aria-invalid={invalid}
          aria-describedby={`${statusId} ${hintId}`}
          maxLength={254}
          required
        />
        {/* Honeypot: hidden from people and assistive tech; a filled value is discarded by the server. */}
        <div className="cd-lf__trap" aria-hidden="true">
          <label htmlFor={`${id}-website`}>Leave this field empty</label>
          <input id={`${id}-website`} name="website" type="text" tabIndex={-1} autoComplete="off" defaultValue="" />
        </div>
        <button type="submit" className="cd-btn cd-btn--lime" disabled={sending} aria-disabled={sending}>
          {sending ? "Saving…" : "Join the launch list"}
          {!sending && <Arrow />}
        </button>
      </div>
      <p id={statusId} className="cd-lf__status" aria-live="polite" data-kind={state.kind}>
        {state.kind === "invalid" && state.message}
        {state.kind === "error" && (
          <>
            {state.message}{" "}
            <a href={LINKS.repo} target="_blank" rel="noopener">
              Open GitHub
            </a>
          </>
        )}
        {state.kind === "closed" && (
          <>
            The launch list isn&rsquo;t open yet.{" "}
            <a href={LINKS.repo} target="_blank" rel="noopener">
              Watch the repository instead
            </a>
          </>
        )}
      </p>
      <p id={hintId} className="cd-lf__hint">
        One email at launch. No tracking pixels. Unsubscribe by replying. <a href={LINKS.privacy}>Privacy</a>
      </p>
    </form>
  );
}
