"use client";

import { TeamView } from "@/components/team/TeamView";
import { RequireAuth } from "@/components/auth/RequireAuth";

export default function TeamPage() {
  return (
    <RequireAuth>
      <TeamView />
    </RequireAuth>
  );
}
