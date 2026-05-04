import { ConnectionDetailView } from "@/components/connections/ConnectionDetailView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default async function ConnectionDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <RequireAuth>
      <ConnectionDetailView connectionId={id} />
    </RequireAuth>
  );
}
