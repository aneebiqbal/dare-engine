import { AppPage } from "@/components/app-page";
import { LabWorkspace } from "@/components/lab";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function LabPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Creative Lab" title="Invention workspace">
      <LabWorkspace />
    </AppPage>
  );
}
