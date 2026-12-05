import { AppPage } from "@/components/app-page";
import { AdminContent } from "@/components/admin/content";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string; channel?: string }> }) {
  const user = await requireAdmin();
  const sp = await searchParams;
  return (
    <AppPage user={user} eyebrow="Command center" title="Content & production" header={false}>
      <AdminContent initialTab={sp.tab} initialChannel={sp.channel} />
    </AppPage>
  );
}
