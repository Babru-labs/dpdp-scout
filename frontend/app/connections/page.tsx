import { ConnectionsView } from "@/components/connections/ConnectionsView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default function ConnectionsPage() {
  return (
    <RequireAuth>
      <ConnectionsView />
    </RequireAuth>
  );
}
