import { AppPage } from "@/components/app-page";
import { AdminOperations } from "@/components/admin-operations";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

// `/admin` itself is redirected to `/` in next.config.mjs (retired gaming-first
// admin home), so the operations dashboard is linked from here.
export default async function AdminOverviewPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Operations" header={false}>
      <AdminOperations />
    </AppPage>
  );
}
