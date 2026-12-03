import { ForgotPassword } from "@/components/forgot-password";
import { Page } from "@/components/page";
import { Reset } from "@/components/reset";

export const dynamic = "force-dynamic";

export default function ResetPage() {
  return (
    <Page eyebrow="Reset password" title="Set a new password">
      <div className="grid gap-4 lg:grid-cols-2">
        <Reset />
        <ForgotPassword />
      </div>
    </Page>
  );
}
