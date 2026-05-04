import { redirect } from "next/navigation";

// /scans is wrapped in RequireAuth, so unauthenticated visitors get
// bounced to /login from there. No client-side auth check needed here.
export default function Home() {
  redirect("/scans");
}
