import { useState, type ReactNode } from "react";
import { Icon, type IconName } from "../../../_components/icon";

export function JobSection({
  title, icon, children, mountWhileOpen = false,
}: {
  title: string;
  icon: IconName;
  children: ReactNode;
  mountWhileOpen?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="group rounded-2xl border border-(--line) bg-white"
      onToggle={event => setOpen(event.currentTarget.open)}
    >
      <summary className="flex cursor-pointer list-none items-center gap-3 rounded-2xl p-4 hover:bg-(--surface) focus-visible:outline-2 focus-visible:outline-(--accent) sm:px-6 [&::-webkit-details-marker]:hidden">
        <span className="grid size-9 place-items-center rounded-xl bg-(--accent-soft) text-(--accent)">
          <Icon name={icon} />
        </span>
        <span className="flex-1 font-semibold">{title}</span>
        <Icon name="chevron" className="size-4 text-(--subtle) group-open:rotate-180" />
      </summary>
      <div className="border-t border-(--line) p-4 sm:p-6">
        {(!mountWhileOpen || open) && children}
      </div>
    </details>
  );
}
