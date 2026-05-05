"use client";

import { AuditLogView } from "@/components/audit/AuditLogView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default function AuditPage() {
  return (
    <RequireAuth>
      <AuditLogView />
    </RequireAuth>
  );
}
