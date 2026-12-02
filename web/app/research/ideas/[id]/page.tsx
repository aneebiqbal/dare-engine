import { AppPage } from "@/components/app-page";
import { ResearchIdea } from "@/components/research-idea";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ResearchIdeaPage({ params }: { params: Promise<{ id: string }> }) {
  const user = await requireUser();
  const { id } = await params;
  return (
    <AppPage user={user} eyebrow="Research" title="Idea" header={false}>
      <ResearchIdea id={id} />
    </AppPage>
  );
}
