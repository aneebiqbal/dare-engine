import { AppPage } from "@/components/app-page";
import { AdminIdeas } from "@/components/admin";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AdminIdeasPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Creator ideas" header={false}>
      <AdminIdeas />
    </AppPage>
  );
}
