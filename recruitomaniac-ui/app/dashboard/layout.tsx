import Link from "next/link";
import { Icon } from "../_components/icon";
import { Logo, secondaryButton } from "../_components/ui";
import "../site.css";

// Shared shell for the logged-in area. Everything under /dashboard uses it.
export default function DashboardLayout({
  children,
}: LayoutProps<"/dashboard">) {
  return (
    <div className="site-root flex flex-1 flex-col bg-(--surface) font-sans text-(--ink) scheme-light selection:bg-(--accent) selection:text-white">
      <header className="border-b border-(--line) bg-white px-4 py-4 sm:px-6">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2">
          <Link href="/" aria-label="Recruitomaniac home" className="inline-flex"><Logo /></Link>
          <nav aria-label="Recruiter workspace" className="flex items-center gap-2 text-sm">
            <Link href="/dashboard" className={`${secondaryButton} px-3 py-2`}><Icon name="briefcase" className="size-4" /> Jobs</Link>
            <Link href="/dashboard/ai-usage" className={`${secondaryButton} px-3 py-2`}><Icon name="chart" className="size-4" /> AI usage</Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-10 sm:px-6">
        {children}
      </main>
    </div>
  );
}
