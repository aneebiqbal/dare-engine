import { AppPage } from "@/components/app-page";
import { Discover } from "@/components/discover";
import { api } from "@/lib/api";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function DiscoverPage() {
  const user = await requireUser();
  // Discovery is scoped to one channel: the first one this owner can research.
  let channelId = "";
  try {
    const res = await api.channels();
    channelId = res.items[0]?.id ?? "";
  } catch {
    channelId = "";
  }
  return (
    <AppPage user={user} eyebrow="Discover" title="Video research" header={false}>
      <Discover channelId={channelId} />
    </AppPage>
  );
}
