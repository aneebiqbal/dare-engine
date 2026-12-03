"use client";

import { useState } from "react";
import { accountApi, accountError } from "@/lib/account-api";
import { Button, Card, Field, Input, Notice } from "./ui";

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
    <Card>
      <div className="flex flex-col gap-4">
        <h2 className="text-base font-medium">Forgot your password?</h2>
        <Field label="Email" hint="We send a one-time link that works for an hour.">
          <Input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && email && void submit()}
          />
        </Field>
        <Button variant="outline" onClick={submit} disabled={busy || !email}>
          {busy ? "Sending…" : "Send a reset link"}
        </Button>
        {message ? (
          <Notice>
            {message} No email provider is set up on this deployment yet; if nothing arrives,
            ask your administrator for the link.
          </Notice>
        ) : null}
        {error ? <Notice tone="warn">{error}</Notice> : null}
      </div>
    </Card>
  );
}
