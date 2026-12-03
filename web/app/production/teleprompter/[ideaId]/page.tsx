import { Teleprompter } from "@/components/production-teleprompter";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** Full-screen teleprompter: no app shell, just the script. */
export default async function TeleprompterPage({
  params,
}: {
  params: Promise<{ ideaId: string }>;
}) {
  await requireUser();
  const { ideaId } = await params;
  return <Teleprompter ideaId={ideaId} />;
}
