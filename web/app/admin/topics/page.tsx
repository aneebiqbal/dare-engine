import { AppPage } from "@/components/app-page";
import { Topics } from "@/components/topics";
import { requireAdmin } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function AdminTopicsPage() {
  const user = await requireAdmin();
  return (
    <AppPage user={user} eyebrow="Admin" title="Topics & research" header={false}>
      <Topics />
    </AppPage>
  );
}
