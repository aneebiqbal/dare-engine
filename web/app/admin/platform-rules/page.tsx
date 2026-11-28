import { AppPage } from "@/components/app-page";
import { PlatformRules } from "@/components/platform-rules";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AdminPlatformRulesPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Platform Intelligence" header={false}>
      <PlatformRules />
    </AppPage>
  );
}
