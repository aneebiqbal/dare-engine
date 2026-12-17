"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button, Field, Input, PageState } from "@/components/ui";
import { ArrowLink } from "./auth/animated";
import { enterApp } from "./auth/enter-app";

function SignUpForm() {
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState(params.get("code") ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [signupOpen, setSignupOpen] = useState(false);
  const [policyChecked, setPolicyChecked] = useState(false);

  useEffect(() => {
    api.csrf().catch(() => {});
    api
      .authPolicy()
      .then((p) => setSignupOpen(Boolean(p.signup_open)))
      .catch(() => {})
      .finally(() => setPolicyChecked(true));
  }, []);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.signUp(email, password, name, code || undefined);
      enterApp();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-up failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <PageState loading={false} error={error} empty={false}>
      <div className="flex flex-col gap-4">
        {signupOpen ? (
          <p className="text-xs leading-relaxed text-muted" data-testid="local-onboarding-note">
            This is your own copy of Clipdesk. Create the account that owns this
            workspace — no invite code needed.
          </p>
        ) : (
          <Field label="Invite code">
            <Input value={code} onChange={(e) => setCode(e.target.value)} data-testid="invite-code" />
          </Field>
        )}
        <Field label="Email">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} data-testid="email" />
        </Field>
        <Field label="Display name">
          <Input value={name} onChange={(e) => setName(e.target.value)} data-testid="display-name" />
        </Field>
        <Field label="Password" hint="At least 10 characters.">
          <Input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            data-testid="password"
            onKeyDown={(e) => e.key === "Enter" && void submit()}
          />
        </Field>
        <Button size="lg" onClick={submit} disabled={busy || !email || !password || !name || !policyChecked} data-testid="signup-submit" data-magnetic>
          {busy ? "Creating account…" : signupOpen ? "Create my workspace" : "Create account"}
        </Button>
        <p className="text-xs text-muted">
          Your account starts in its own private organization. We send a link to confirm your email
          address; until then the address shows as unverified in Settings.
        </p>
        <p className="text-xs text-muted">
          Already have an account?{" "}
          <ArrowLink href="/signin" className="text-xs">
            Sign in
          </ArrowLink>
        </p>
      </div>
    </PageState>
  );
}

export function SignUp() {
  return (
    <Suspense>
      <SignUpForm />
    </Suspense>
  );
}
