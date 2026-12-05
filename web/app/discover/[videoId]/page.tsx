import { AppPage } from "@/components/app-page";
import { VideoReference } from "@/components/video-reference";
import { api } from "@/lib/api";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function VideoReferencePage({
  params,
}: {
  params: Promise<{ videoId: string }>;
}) {
  const { videoId } = await params;
  const user = await requireUser();
  let channelId = "";
  try {
    const res = await api.channels();
    channelId = res.items[0]?.id ?? "";
  } catch {
    channelId = "";
  }
  return (
    <AppPage user={user} eyebrow="Discover" title="Video reference" header={false}>
      <VideoReference channelId={channelId} videoId={videoId} />
    </AppPage>
  );
}
