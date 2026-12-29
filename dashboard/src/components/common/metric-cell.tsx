import * as React from 'react';

import { cn } from '@/lib/utils';

/**
 * A single number.
 *
 * Not a chart. A gauge adds a scale and a colour judgement and
 * communicates less than the number does — and the number is what
 * the reader came for.
 */
export function MetricCell({
  label,
  value,
  hint,
  className,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'flex flex-col gap-1 border-l border-border px-4 py-3 first:border-l-0 first:pl-0',
        className,
      )}
    >
      <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        {label}
      </span>
      <span
        data-numeric
        className="font-mono text-2xl leading-none tracking-tight text-foreground"
      >
        {value}
      </span>
      {hint ? (
        <span className="font-mono text-[11px] text-muted-foreground">{hint}</span>
      ) : null}
    </div>
  );
}

export function MetricStrip({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      data-slot="metric-strip"
      className={cn(
        'grid grid-cols-2 gap-y-4 rounded-md border border-border px-4 py-1 sm:grid-cols-3 xl:grid-cols-6',
        className,
      )}
    >
      {children}
    </div>
  );
}
