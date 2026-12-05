import { AppPage } from "@/components/app-page";
import { Brain } from "@/components/creator/brain";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function BrainPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="My Brain" title="My Brain" header={false}>
      <Brain />
    </AppPage>
  );
}
