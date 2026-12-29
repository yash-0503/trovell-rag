import * as React from 'react';

import { Badge } from '@/components/ui/badge';

export type SupportLevel = 'supported' | 'read-only' | 'planned';

/**
 * What a capability is.
 *
 * The level comes from the server (`/api/config`'s `capabilities`),
 * never from the shape of a response. A capability the server does
 * not offer is rendered as *planned*, not hidden — the dashboard
 * never infers a capability from a 404.
 */
export function SupportBadge({ level }: { level: SupportLevel | string }) {
  const normalized = level.toLowerCase();
  if (normalized === 'supported') {
    return (
      <Badge variant="success" className="border-border">
        Supported
      </Badge>
    );
  }
  if (normalized === 'read-only') {
    return <Badge variant="outline">Read-only</Badge>;
  }
  return <Badge variant="outline" aria-label="Planned">Planned</Badge>;
}
