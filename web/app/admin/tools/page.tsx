import { AppPage } from "@/components/app-page";
import { AdminTools } from "@/components/admin/tools";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string; channel?: string }> }) {
  const user = await requireAdmin();
  const sp = await searchParams;
  return (
    <AppPage user={user} eyebrow="Command center" title="Tools & integrations" header={false}>
      <AdminTools initialTab={sp.tab} initialChannel={sp.channel} />
    </AppPage>
  );
}
