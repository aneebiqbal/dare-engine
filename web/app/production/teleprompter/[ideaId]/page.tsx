import { Teleprompter } from "@/components/production-teleprompter";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** Full-screen teleprompter: no app shell, just the script. */
export default async function TeleprompterPage({
  params,
  searchParams,
}: {
  params: Promise<{ ideaId: string }>;
  searchParams: Promise<{ scene?: string }>;
}) {
  await requireUser();
  const { ideaId } = await params;
  const query = await searchParams;
  const scene = Number(query.scene);
  return <Teleprompter ideaId={ideaId} initialScene={Number.isFinite(scene) ? scene : undefined} />;
}
