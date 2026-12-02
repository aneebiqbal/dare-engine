import { AppPage } from "@/components/app-page";
import { PipelineCenter } from "@/components/pipeline-center";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function PipelinesPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Settings" title="Pipeline Center" header={false}>
      <PipelineCenter />
    </AppPage>
  );
}
