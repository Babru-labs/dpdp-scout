import { ScanDetailView } from "@/components/scans/ScanDetailView";

export default async function ScanPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ScanDetailView scanId={id} />;
}
