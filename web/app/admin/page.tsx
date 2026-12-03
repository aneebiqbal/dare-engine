import { AppPage } from "@/components/app-page";
import { AdminOperations } from "@/components/admin-operations";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AdminPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Operations" header={false}>
      <AdminOperations />
    </AppPage>
  );
}
