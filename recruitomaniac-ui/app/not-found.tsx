import Link from "next/link";
import { Icon } from "./_components/icon";
import { panelClass, primaryButton, secondaryButton } from "./_components/ui";
import "./site.css";

export default function NotFound() {
  return (
    <div className="site-root grid flex-1 place-items-center bg-(--surface) px-4 py-12 font-sans text-(--ink) scheme-light">
      <section className={`${panelClass} w-full max-w-md space-y-4`}>
        <Icon name="focus" className="size-6 text-(--accent)" />
        <h1 className="text-2xl font-semibold tracking-tight">Page unavailable</h1>
        <p className="text-sm leading-6 text-(--body)">This link may have changed, or the job opening may have closed.</p>
        <div className="flex flex-wrap gap-2 text-sm">
          <Link href="/jobs" className={`${primaryButton} px-4 py-2`}>Browse open jobs</Link>
          <Link href="/" className={`${secondaryButton} px-4 py-2`}>Back to home</Link>
        </div>
      </section>
    </div>
  );
}
