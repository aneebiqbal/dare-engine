"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button, Field, Input, PageState } from "@/components/ui";
import { ArrowLink } from "./auth/animated";

function ResetForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.csrf().catch(() => {});
  }, []);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.resetPassword(token, password);
      router.push("/signin");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <PageState loading={false} error={error} empty={false}>
      <div className="flex flex-col gap-4">
        <Field label="One-time reset token">
          <Input value={token} onChange={(e) => setToken(e.target.value)} />
        </Field>
        <Field label="New password" hint="At least 10 characters.">
          <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Button size="lg" onClick={submit} disabled={busy || !token || !password} data-magnetic>
          {busy ? "Resetting…" : "Reset password"}
        </Button>
        <p className="text-xs text-muted">
          <ArrowLink href="/signin" className="text-xs">
            Back to sign in
          </ArrowLink>
        </p>
      </div>
    </PageState>
  );
}

export function Reset() {
  return (
    <Suspense>
      <ResetForm />
    </Suspense>
  );
}
