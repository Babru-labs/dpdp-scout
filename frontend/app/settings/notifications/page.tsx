"use client";

import { NotificationsView } from "@/components/notifications/NotificationsView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default function NotificationsPage() {
  return (
    <RequireAuth>
      <NotificationsView />
    </RequireAuth>
  );
}
