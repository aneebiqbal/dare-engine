import { AppPage } from "@/components/app-page";
import { IdeasWorkspace } from "@/components/creator/ideas";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function IdeasPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Ideas" title="Ideas" header={false}>
      <IdeasWorkspace />
    </AppPage>
  );
}
