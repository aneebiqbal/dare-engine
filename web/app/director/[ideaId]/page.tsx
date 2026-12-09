import { AppPage } from "@/components/app-page";
import { DirectorWorkspace } from "@/components/director-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** The Director: one video's complete production plan, stage by stage. */
export default async function DirectorIdeaPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const { ideaId } = await params;
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Director" title="Director" header={false}>
      <DirectorWorkspace ideaId={ideaId} />
    </AppPage>
  );
}
