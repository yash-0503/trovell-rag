import * as React from 'react';

import { cn } from '@/lib/utils';

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-4 pb-5">
      <div className="min-w-0">
        {eyebrow ? (
          <p className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            {eyebrow}
          </p>
        ) : null}
        <h1
          tabIndex={-1}
          className="mt-1 text-xl font-semibold tracking-tight outline-none"
        >
          {title}
        </h1>
        {description ? (
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function PageToolbar({
  filters,
  count,
  actions,
  className,
}: {
  filters?: React.ReactNode;
  count?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'sticky top-0 z-20 -mx-4 flex flex-wrap items-center justify-between gap-3 border-b border-border bg-background/95 px-4 py-2.5 backdrop-blur md:-mx-6 md:px-6',
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-2">{filters}</div>
      <div className="flex items-center gap-2">
        {count ? (
          <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            {count}
          </span>
        ) : null}
        {actions}
      </div>
    </div>
  );
}
