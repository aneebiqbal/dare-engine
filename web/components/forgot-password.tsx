"use client";

import { useState } from "react";
import { accountApi, accountError } from "@/lib/account-api";
import { Button, Field, Input, Notice } from "./ui";

/** Self-service "forgot password". The answer is the same whether or not the
 * address has an account. */
export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const out = await accountApi.forgotPassword(email.trim());
      setMessage(out.message);
    } catch (e) {
      setError(accountError(e, "Could not start a reset"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Field label="Email" hint="We send a one-time link that works for an hour.">
        <Input
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && email && void submit()}
        />
      </Field>
      <Button variant="outline" onClick={submit} disabled={busy || !email} data-magnetic>
        {busy ? "Sending…" : "Send a reset link"}
      </Button>
      {message ? (
        <Notice>
          {message} No email provider is set up on this deployment yet; if nothing arrives, ask
          your administrator for the link.
        </Notice>
      ) : null}
      {error ? <Notice tone="warn">{error}</Notice> : null}
    </div>
  );
}
