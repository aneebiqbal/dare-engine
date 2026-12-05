import { AppPage } from "@/components/app-page";
import { ResearchDesk } from "@/components/creator/research-desk";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ResearchPage({
  searchParams,
}: {
  searchParams: Promise<{ channel?: string; channel_id?: string }>;
}) {
  const user = await requireUser();
  const { channel, channel_id } = await searchParams;
  return (
    <AppPage user={user} eyebrow="Research" title="Research" header={false}>
      <ResearchDesk initialChannel={channel_id ?? channel ?? ""} />
    </AppPage>
  );
}
