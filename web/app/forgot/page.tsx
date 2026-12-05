import { AuthCard, AuthLayout } from "@/components/auth/auth-layout";
import { ForgotPassword } from "@/components/forgot-password";

export const dynamic = "force-dynamic";

export default function ForgotPage() {
  return (
    <AuthLayout
      index="Reset password"
      title="Forgot your password?"
      lede="Enter your email and we send a one-time link. It works for an hour, whether or not the address has an account."
    >
      <AuthCard>
        <ForgotPassword />
      </AuthCard>
    </AuthLayout>
  );
}
