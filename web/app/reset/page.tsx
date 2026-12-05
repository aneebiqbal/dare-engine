import Link from "next/link";
import { AuthCard, AuthLayout } from "@/components/auth/auth-layout";
import { Reset } from "@/components/reset";

export const dynamic = "force-dynamic";

export default function ResetPage() {
  return (
    <AuthLayout
      index="Reset password"
      title="Set a new password"
      lede="Paste the token from your reset email, then choose a new password. The link works once, for an hour."
    >
      <AuthCard>
        <Reset />
        <p className="mt-5 text-xs text-muted">
          No token?{" "}
          <Link href="/forgot" className="text-text underline decoration-border underline-offset-4 hover:text-accent">
            Request a new reset link
          </Link>
        </p>
      </AuthCard>
    </AuthLayout>
  );
}
