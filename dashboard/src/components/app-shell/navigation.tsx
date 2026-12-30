'use client';

import * as React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  ActivityIcon,
  FileTextIcon,
  FlaskConicalIcon,
  LayoutDashboardIcon,
  LibraryIcon,
  Settings2Icon,
  TerminalSquareIcon,
} from 'lucide-react';

import { cn } from '@/lib/utils';

export interface NavItem {
  label: string;
  /** The app's own path — *without* the basePath.
   *
   *  Next prepends the basePath itself, so a href that already
   *  carries it ends up doubled: `/dashboard` + `/dashboard/overview`
   *  is `/dashboard/dashboard/overview`, which is a 404. */
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  /** A stage-2 module. It is listed from the start so the navigation
   *  does not reshuffle later, and marked so nobody expects it to
   *  work yet. */
  planned?: boolean;
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
}

export const navigation: NavGroup[] = [
  {
    items: [{ label: 'Overview', href: '/overview', icon: LayoutDashboardIcon }],
  },
  {
    label: 'Corpus',
    items: [
      { label: 'Knowledge bases', href: '/knowledge-bases', icon: LibraryIcon },
      { label: 'Documents', href: '/documents', icon: FileTextIcon },
      { label: 'Playground', href: '/playground', icon: FlaskConicalIcon },
    ],
  },
  {
    label: 'Operations',
    items: [
      { label: 'Observability', href: '/observability', icon: ActivityIcon },
      { label: 'Configuration', href: '/configuration', icon: Settings2Icon, planned: true },
    ],
  },
  {
    label: 'Resources',
    items: [{ label: 'Developers', href: '/developers', icon: TerminalSquareIcon, planned: true }],
  },
];

export function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <nav aria-label="Sections" className="flex flex-col gap-5 py-3">
      {navigation.map((group, index) => (
        <div key={group.label ?? index} className="flex flex-col gap-0.5">
          {group.label ? (
            <p className="px-3 pb-1 font-mono text-[11px] tracking-label uppercase text-muted-foreground">
              {group.label}
            </p>
          ) : null}
          {group.items.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'group relative flex items-center gap-2.5 rounded-md px-3 py-1.5 text-sm transition-colors',
                  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
                  active
                    ? 'bg-accent font-medium text-foreground'
                    : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground',
                )}
              >
                {/*
                 * The active marker is a 2px rail, not a filled pill.
                 * It says "you are here" without turning the sidebar
                 * into a stack of buttons.
                 */}
                <span
                  aria-hidden
                  className={cn(
                    'absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-r-full transition-colors',
                    // The signal *fill* on the accent wash is 2.32:1 —
                    // the wash already contains that orange. The dim
                    // signal is the brand's signal-text colour, and it
                    // clears 3:1 on both grounds.
                    active ? 'bg-signal-dim dark:bg-signal' : 'bg-transparent',
                  )}
                />
                <Icon
                  className={cn(
                    'size-4 shrink-0',
                    active && 'text-signal-dim dark:text-signal',
                  )}
                />
                <span className="truncate">{item.label}</span>
                {item.planned ? (
                  /*
                   * The foreground colour, not the muted one: this
                   * label can sit on the active item's accent
                   * background, which is a 12% orange wash — and the
                   * muted foreground is only 4.31:1 there, which fails
                   * AA. The foreground clears it on both grounds.
                   */
                  <span className="ml-auto font-mono text-[10px] tracking-label uppercase text-foreground/70">
                    Stage 2
                  </span>
                ) : null}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
