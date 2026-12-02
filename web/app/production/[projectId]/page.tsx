import { AppPage } from "@/components/app-page";
import { ProductionProject } from "@/components/production-project";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ProductionProjectPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const user = await requireUser();
  const { projectId } = await params;
  return (
    <AppPage user={user} eyebrow="Production" title="Production project" header={false}>
      <ProductionProject projectId={projectId} />
    </AppPage>
  );
}
