import { ConnectionDetailView } from "@/components/connections/ConnectionDetailView";

export default async function ConnectionDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ConnectionDetailView connectionId={id} />;
}
