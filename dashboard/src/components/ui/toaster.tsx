'use client';

import { Toaster as SonnerToaster } from 'sonner';

export function Toaster() {
  return (
    <SonnerToaster
      position="bottom-right"
      toastOptions={{
        classNames: {
          toast:
            'group rounded-md border border-border bg-popover text-popover-foreground text-sm shadow-xl',
          description: 'text-muted-foreground',
        },
      }}
    />
  );
}
