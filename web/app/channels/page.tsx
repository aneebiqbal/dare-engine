import { AppPage } from "@/components/app-page";
import { ChannelsList } from "@/components/channels";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ChannelsPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Workspace" title="Channels" header={false}>
      <ChannelsList />
    </AppPage>
  );
}
