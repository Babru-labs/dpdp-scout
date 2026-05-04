import { ScanDetailView } from "@/components/scans/ScanDetailView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default async function ScanPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <RequireAuth>
      <ScanDetailView scanId={id} />
    </RequireAuth>
  );
}
