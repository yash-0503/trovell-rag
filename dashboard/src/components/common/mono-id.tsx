'use client';

import * as React from 'react';
import { CheckIcon, CopyIcon } from 'lucide-react';

import { cn } from '@/lib/utils';

export function CopyButton({
  value,
  label,
  className,
}: {
  value: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = React.useState(false);

  return (
    <button
      type="button"
      className={cn(
        'inline-flex items-center gap-1 rounded-sm px-1 py-0.5 font-mono text-[11px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
        className,
      )}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          setTimeout(() => setCopied(false), 1200);
        } catch {
          // The clipboard refused. The value is on screen; the reader
          // can select it.
        }
      }}
      aria-label={label ? `Copy ${label}` : 'Copy'}
    >
      {copied ? <CheckIcon className="size-3" /> : <CopyIcon className="size-3" />}
      {copied ? 'Copied' : 'Copy'}
    </button>
  );
}

/** An identifier, in mono, truncated — with the full value on hover
 *  and a way to copy it. */
export function MonoId({
  value,
  chars = 12,
  className,
  copyable = true,
}: {
  value: string | null | undefined;
  chars?: number;
  className?: string;
  copyable?: boolean;
}) {
  if (!value) return <span className="text-muted-foreground">—</span>;
  const short = value.length > chars ? `${value.slice(0, chars)}…` : value;
  return (
    <span className={cn('inline-flex items-center gap-1', className)} title={value}>
      <code className="font-mono text-xs text-foreground/90">{short}</code>
      {copyable ? <CopyButton value={value} label={value} className="opacity-0 group-hover:opacity-100" /> : null}
    </span>
  );
}
