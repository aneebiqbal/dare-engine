import { AppPage } from "@/components/app-page";
import { RecordingWorkspace } from "@/components/recording/recording-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** Scene-by-scene recording workspace for one saved script. */
export default async function RecordPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const user = await requireUser();
  const { ideaId } = await params;
  return (
    <AppPage user={user} eyebrow="Production" title="Recording" header={false}>
      <RecordingWorkspace ideaId={ideaId} />
    </AppPage>
  );
}
