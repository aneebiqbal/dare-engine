import { AppPage } from "@/components/app-page";
import { LocalWorkers } from "@/components/local-workers";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AdminLocalWorkersPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="System" title="Local AI workers" header={false}>
      <LocalWorkers />
    </AppPage>
  );
}
