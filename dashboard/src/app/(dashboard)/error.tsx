'use client';

import { Button } from '@/components/ui/button';

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex flex-col items-start gap-4 rounded-md border border-destructive/40 bg-destructive/10 p-6">
      <div>
        <h1 className="text-lg font-medium text-destructive">This page could not load</h1>
        <p className="mt-1 max-w-lg text-sm text-destructive/90">
          {error.message || 'An unexpected error occurred.'}
        </p>
        {error.digest ? (
          <p className="mt-2 font-mono text-xs text-destructive/80">error id: {error.digest}</p>
        ) : null}
      </div>
      <Button variant="outline" onClick={reset}>
        Try again
      </Button>
    </div>
  );
}
