import { AppPage } from "@/components/app-page";
import { Library } from "@/components/creator/library";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function LibraryPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Library" title="Library" header={false}>
      <Library />
    </AppPage>
  );
}
