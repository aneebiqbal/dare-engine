import { Page } from "@/components/page";
import { VerifyEmail } from "@/components/verify-email";

export const dynamic = "force-dynamic";

export default function VerifyPage() {
  return (
    <Page eyebrow="Verify email" title="Confirm your email address">
      <VerifyEmail />
    </Page>
  );
}
