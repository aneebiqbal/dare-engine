import { AuthCard, AuthLayout } from "@/components/auth/auth-layout";
import { SignIn } from "@/components/signin";

export const dynamic = "force-dynamic";

export default function SignInPage() {
  return (
    <AuthLayout
      index="Sign in"
      title="Sign in to Clipdesk"
      lede="Research, invention, scripts and production in one place. Pick up where you left off."
    >
      <AuthCard>
        <SignIn />
      </AuthCard>
    </AuthLayout>
  );
}
