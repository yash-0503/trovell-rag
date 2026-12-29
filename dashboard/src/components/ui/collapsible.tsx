'use client';

import * as React from 'react';

import { cn } from '@/lib/utils';

function Collapsible({ className, ...props }: React.ComponentProps<'div'>) {
  return <div data-slot="collapsible" className={cn(className)} {...props} />;
}

function CollapsibleTrigger({ className, ...props }: React.ComponentProps<'button'>) {
  return (
    <button
      type="button"
      data-slot="collapsible-trigger"
      className={cn(
        'flex w-full items-center justify-between gap-2 text-left text-sm font-medium',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
        className,
      )}
      {...props}
    />
  );
}

function CollapsibleContent({ className, ...props }: React.ComponentProps<'div'>) {
  return (
    <div
      data-slot="collapsible-content"
      className={cn('overflow-hidden text-sm', className)}
      {...props}
    />
  );
}

export { Collapsible, CollapsibleContent, CollapsibleTrigger };
