import { AuthCard, AuthLayout } from "@/components/auth/auth-layout";
import { VerifyEmail } from "@/components/verify-email";

export const dynamic = "force-dynamic";

export default function VerifyPage() {
  return (
    <AuthLayout
      index="Verify email"
      title="Confirm your email"
      lede="One last step. We check the single-use link once, then your address shows as verified in Settings."
    >
      <AuthCard>
        <VerifyEmail />
      </AuthCard>
    </AuthLayout>
  );
}
