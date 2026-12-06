// TEMPORARY (agent E verification only, never committed): mounts SceneScript.
import { AppPage } from "@/components/app-page";
import { SceneScript } from "@/components/script";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const user = await requireUser();
  const { id } = await params;
  return (
    <AppPage user={user} eyebrow="Research" title="Scenes" header={false}>
      <div className="mx-auto w-full max-w-4xl">
        <SceneScript ideaId={id} />
      </div>
    </AppPage>
  );
}
