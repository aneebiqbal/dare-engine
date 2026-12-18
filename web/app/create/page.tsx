import { AppPage } from "@/components/app-page";
import { CreateWorkspace } from "@/components/creator/create-workspace";
import { StudioWorkspace } from "@/components/creator/studio-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/**
 * Create (Mission 027).
 *
 * With an idea, this is the one unified production workspace: preparation,
 * recording, analysis, moments, narration, editing and export are contextual
 * states of one project, not separate destinations. Without an idea it is the
 * place to choose what to make next.
 */
export default async function CreatePage({
  searchParams,
}: {
  searchParams: Promise<{ channel?: string; idea?: string }>;
}) {
  const user = await requireUser();
  const { channel, idea } = await searchParams;

  if (idea) {
    return (
      <AppPage user={user} eyebrow="Create" title="Your video" header={false}>
        <StudioWorkspace ideaId={idea} />
      </AppPage>
    );
  }

  return (
    <AppPage user={user} eyebrow="Create" title="What are we making today?" header={false}>
      <CreateWorkspace channelId={channel ?? null} />
    </AppPage>
  );
}