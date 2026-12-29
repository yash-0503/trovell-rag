import Link from 'next/link';

import { Button } from '@/components/ui/button';

export default function NotFound() {
  return (
    <div className="flex flex-col items-start gap-4 py-16">
      <p className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        404
      </p>
      <h1 className="text-xl font-semibold tracking-tight">No such page</h1>
      <p className="max-w-md text-sm text-muted-foreground">
        The dashboard has no page at this address. The Overview is where most people
        start.
      </p>
      <Button asChild>
        <Link href="/dashboard/overview">Go to Overview</Link>
      </Button>
    </div>
  );
}
