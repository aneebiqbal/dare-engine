import { AppPage } from "@/components/app-page";
import { AdminChannels } from "@/components/admin/channels";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string; channel?: string }> }) {
  const user = await requireAdmin();
  const sp = await searchParams;
  return (
    <AppPage user={user} eyebrow="Command center" title="Channels" header={false}>
      <AdminChannels initialTab={sp.tab} initialChannel={sp.channel} />
    </AppPage>
  );
}
