import { AppPage } from "@/components/app-page";
import { AdminCreators } from "@/components/admin/creators";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string; channel?: string }> }) {
  const user = await requireAdmin();
  const sp = await searchParams;
  return (
    <AppPage user={user} eyebrow="Command center" title="Creators" header={false}>
      <AdminCreators initialTab={sp.tab} initialChannel={sp.channel} />
    </AppPage>
  );
}
