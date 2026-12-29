'use client';

import * as React from 'react';

import { cn } from '@/lib/utils';

/**
 * A table that becomes a card list on a narrow screen.
 *
 * A horizontally scrolling eight-column grid on a phone is a common
 * and easy miss: it does not fail a build, and it does not look
 * broken on a desktop. It just makes the product unusable for
 * whoever is reading it on a train.
 *
 * So the table is `hidden md:block` and the cards are `md:hidden`.
 * Both are rendered — the markup is duplicated — because a table
 * that becomes a stack of divs is not a table any more, and the
 * semantics are worth keeping for the screen reader.
 */
export function ResponsiveTable({
  table,
  cards,
  className,
}: {
  /** The table, for the wide layout. */
  table: React.ReactNode;
  /** The card list, for the narrow one. */
  cards: React.ReactNode;
  className?: string;
}) {
  return (
    <>
      <div className={cn('hidden md:block', className)}>{table}</div>
      <div className="md:hidden">{cards}</div>
    </>
  );
}

/** One row, as a card.
 *
 *  A label/value pair per line: the column heading becomes the
 *  label, so the card reads like the table row it replaces.
 */
export function RecordCard({
  label,
  children,
  className,
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex items-baseline justify-between gap-3 py-1.5', className)}>
      <span className="shrink-0 font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        {label}
      </span>
      <span className="min-w-0 truncate text-right text-sm">{children}</span>
    </div>
  );
}

/** A list of cards, one per row. */
export function CardList({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <ul className={cn('flex flex-col divide-y divide-border rounded-md border border-border', className)}>
      {children}
    </ul>
  );
}

export function CardListItem({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <li className={cn('px-3 py-2', className)}>{children}</li>;
}
