import { AppPage } from "@/components/app-page";
import { Create } from "@/components/create";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function CreatePage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Create" title="What is worth creating today?" header={false}>
      <Create />
    </AppPage>
  );
}
