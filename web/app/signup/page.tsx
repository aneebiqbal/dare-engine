import { AuthCard, AuthLayout } from "@/components/auth/auth-layout";
import { SignUp } from "@/components/signup";

export const dynamic = "force-dynamic";

export default function SignUpPage() {
  return (
    <AuthLayout
      index="Create account"
      title="Create your account"
      lede="One account, your own private organization. On your own copy of Clipdesk no invite code is needed."
    >
      <AuthCard>
        <SignUp />
      </AuthCard>
    </AuthLayout>
  );
}
