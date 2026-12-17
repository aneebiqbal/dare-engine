"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button, Eyebrow, Field, Input, PageState, useToast } from "@/components/ui";
import { ArrowLink } from "./auth/animated";
import { enterApp } from "./auth/enter-app";

const DEV = process.env.NEXT_PUBLIC_DEV_AUTH === "1";
const DEV_USERS = ["Alice", "Bob", "Admin"];

export function SignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [signupOpen, setSignupOpen] = useState(false);
  const toast = useToast();

  useEffect(() => {
    // Establish the CSRF cookie before any state-changing request.
    api.csrf().catch(() => {});
    api.authPolicy().then((p) => setSignupOpen(Boolean(p.signup_open))).catch(() => {});
  }, []);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.signIn(email, password);
      enterApp();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  async function devSignIn(name: string) {
    setBusy(true);
    setError(null);
    try {
      await api.devSignIn(name);
      enterApp();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <PageState loading={false} error={error} empty={false}>
      <div className="flex flex-col gap-4">
        <Eyebrow>Email and password</Eyebrow>
        <Field label="Email">
          <Input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            data-testid="email"
          />
        </Field>
        <Field label="Password">
          <Input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            data-testid="password"
            onKeyDown={(e) => e.key === "Enter" && void submit()}
          />
        </Field>
        <Button size="lg" onClick={submit} disabled={busy || !email || !password} data-testid="signin-submit" data-magnetic>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
        <p className="text-xs text-muted">
          <ArrowLink href="/forgot" className="text-xs">
            Forgot your password?
          </ArrowLink>
        </p>
        <p className="text-xs text-muted">
          New here?{" "}
          <ArrowLink href="/signup" className="text-xs">
            {signupOpen ? "Create your workspace" : "Sign up with an invite code"}
          </ArrowLink>
        </p>

        <div className="mt-2 flex flex-col gap-3 border-t border-border pt-5">
          <Eyebrow>Development sign-in</Eyebrow>
          <p className="text-xs leading-relaxed text-muted">
            Creates a real user and a real session in the database. Enabled only in tests.
          </p>
          {DEV ? (
            <div className="flex flex-wrap gap-2.5">
              {DEV_USERS.map((name) => (
                <Button
                  key={name}
                  variant="outline"
                  size="sm"
                  data-testid={`signin-${name.toLowerCase()}`}
                  disabled={busy}
                  onClick={() => devSignIn(name)}
                >
                  Continue as {name}
                </Button>
              ))}
            </div>
          ) : (
            <p className="text-xs text-muted">Development sign-in is disabled.</p>
          )}
        </div>
      </div>
    </PageState>
  );
}
