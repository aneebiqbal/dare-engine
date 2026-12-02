import { AppPage } from "@/components/app-page";
import { ProductionBoard } from "@/components/production-board";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function ProductionPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Production" title="Production" header={false}>
      <ProductionBoard user={user} />
    </AppPage>
  );
}
