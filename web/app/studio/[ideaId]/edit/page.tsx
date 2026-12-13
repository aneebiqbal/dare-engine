import { EditorWorkspace } from "@/components/editor/editor-workspace";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/**
 * Dedicated editing focus mode. The app shell detects this route and steps
 * aside (no sidebar, activity rail or assistant dock), so the canvas owns the
 * viewport.
 */
export default async function StudioEditPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const user = await requireUser();
  const { ideaId } = await params;
  void user;
  return <EditorWorkspace ideaId={ideaId} />;
}
