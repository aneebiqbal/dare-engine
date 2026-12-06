import { AppPage } from "@/components/app-page";
import { ScriptsWorkspace } from "@/components/creator/scripts-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** Canonical Scripts workspace — a few exceptional, fully written videos. */
export default async function ScriptsPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Scripts" title="Scripts" header={false}>
      <ScriptsWorkspace />
    </AppPage>
  );
}
