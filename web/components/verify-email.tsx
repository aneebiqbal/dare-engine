"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { accountApi, accountError } from "@/lib/account-api";
import { Card, Notice, Skeleton } from "./ui";

function VerifyInner() {
  const params = useSearchParams();
  const token = params.get("token") ?? "";
  const [state, setState] = useState<"working" | "done" | "failed">(token ? "working" : "failed");
  const [error, setError] = useState<string | null>(token ? null : "This link has no token.");
  const sent = useRef(false);

  useEffect(() => {
    // Redeem once: the link is single use, so a second render must not resend.
    if (!token || sent.current) return;
    sent.current = true;
    accountApi
      .confirmVerification(token)
      .then(() => setState("done"))
      .catch((e) => {
        setError(accountError(e, "This link is not valid or has expired."));
        setState("failed");
      });
  }, [token]);

  return (
    <Card>
      <div className="flex flex-col gap-4">
        {state === "working" ? <Skeleton className="h-8" /> : null}
        {state === "done" ? <Notice>Your email address is verified.</Notice> : null}
        {state === "failed" ? (
          <Notice tone="warn">
            {error} Signed in? Request a new link from Settings.
          </Notice>
        ) : null}
        <p className="text-xs text-muted">
          <Link href="/settings" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
            Go to settings
          </Link>
        </p>
      </div>
    </Card>
  );
}

export function VerifyEmail() {
  return (
    <Suspense fallback={<Skeleton className="h-16" />}>
      <VerifyInner />
    </Suspense>
  );
}
