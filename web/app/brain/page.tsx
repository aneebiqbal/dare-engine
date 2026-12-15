import { AppPage } from "@/components/app-page";
import { Brain } from "@/components/creator/brain";
import { ProductionActivity } from "@/components/creator/production-activity";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function BrainPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="My Brain" title="My Brain" header={false}>
      <div className="flex flex-col gap-4">
        <ProductionActivity />
        <Brain />
      </div>
    </AppPage>
  );
}