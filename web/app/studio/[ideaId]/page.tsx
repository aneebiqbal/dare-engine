import { AppPage } from "@/components/app-page";
import { StudioWorkspace } from "@/components/creator/studio-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function StudioPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const user = await requireUser();
  const { ideaId } = await params;
  return (
    <AppPage user={user} eyebrow="Studio" title="Creative Studio" header={false}>
      <StudioWorkspace ideaId={ideaId} />
    </AppPage>
  );
}
