import { ConnectionsView } from "@/components/connections/ConnectionsView";
import { DEMO_CONNECTION_LIST } from "@/lib/fixtures";

export default function ConnectionsPage() {
  return <ConnectionsView connections={DEMO_CONNECTION_LIST} />;
}
