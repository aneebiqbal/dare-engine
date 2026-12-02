import { AppPage } from "@/components/app-page";
import { ChannelDetail } from "@/components/channel-detail";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ChannelDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Workspace" title="Channel" header={false}>
      <ChannelDetail channelId={id} />
    </AppPage>
  );
}
