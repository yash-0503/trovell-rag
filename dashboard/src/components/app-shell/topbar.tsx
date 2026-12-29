'use client';

import * as React from 'react';
import { useSyncExternalStore } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  CircleHelpIcon,
  LockIcon,
  MenuIcon,
  MoonIcon,
  RefreshCwIcon,
  SunIcon,
  TriangleAlertIcon,
} from 'lucide-react';
import { useTheme } from 'next-themes';

import { CommandPalette } from '@/components/app-shell/command-palette';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useConnection } from '@/hooks/use-connection';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();

  // The theme is only known on the client. Rendering the wrong icon
  // on the server and swapping it after hydration is a visible
  // flicker, so the button is blank until the client has mounted.
  //
  // `useSyncExternalStore` is the right primitive for "have we
  // hydrated yet" — it is what it exists for, and it does not need a
  // state update in an effect to get there.
  const mounted = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

  if (!mounted) {
    return <Button variant="ghost" size="icon" aria-label="Toggle theme" disabled />;
  }

  const dark = resolvedTheme === 'dark';
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
      onClick={() => setTheme(dark ? 'light' : 'dark')}
    >
      {dark ? <SunIcon /> : <MoonIcon />}
    </Button>
  );
}

export function ConnectionBadge() {
  const connection = useConnection();
  const [open, setOpen] = React.useState(false);

  const label =
    connection.state === 'open'
      ? connection.authRequired
        ? 'Connected'
        : 'Local · no API key'
      : connection.state === 'probing'
        ? 'Checking…'
        : connection.state === 'unreachable'
          ? 'Unreachable'
          : 'Not connected';

  const tone =
    connection.state === 'open'
      ? connection.authRequired
        ? 'bg-primary'
        : 'bg-emerald-500'
      : connection.state === 'probing'
        ? 'bg-muted-foreground/50 animate-pulse'
        : connection.state === 'unreachable'
          ? 'bg-destructive'
          : 'bg-amber-500';

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" className="gap-2">
            <span
              aria-hidden
              className={`size-1.5 rounded-full ${tone}`}
            />
            <span className="hidden sm:inline">{label}</span>
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-64">
          <DropdownMenuLabel>Connection</DropdownMenuLabel>
          <div className="px-2 py-1.5 text-sm text-muted-foreground">
            {connection.state === 'open' && !connection.authRequired ? (
              <p>
                This server has no API key set, so every endpoint — including ingest
                and search — is open to anyone who can reach it.
              </p>
            ) : connection.state === 'open' ? (
              <p>Authenticated with the API key.</p>
            ) : connection.state === 'unreachable' ? (
              <p>The server did not answer. Is it still running?</p>
            ) : (
              <p>A key is needed to reach this server&apos;s API.</p>
            )}
          </div>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setOpen(true)}>
            <LockIcon />
            {connection.remembered ? 'Change the API key' : 'Enter the API key'}
          </DropdownMenuItem>
          {connection.remembered ? (
            <DropdownMenuItem onSelect={() => connection.clearKey()}>
              Forget the key
            </DropdownMenuItem>
          ) : null}
          <DropdownMenuItem onSelect={() => connection.refresh()}>
            <RefreshCwIcon />
            Re-check
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ConnectGate open={open} onOpenChange={setOpen} />
    </>
  );
}

/**
 * The connect gate.
 *
 * A dialog rather than a page, because it has to be able to appear
 * over any deep link — a reader who follows a URL to a document and
 * has no key should still end up in the right place once they have
 * one.
 */
export function ConnectGate({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const connection = useConnection();
  const [key, setKey] = React.useState('');
  const [remember, setRemember] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [checking, setChecking] = React.useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!key.trim()) return;
    setChecking(true);
    setError(null);
    connection.setKey(key.trim(), remember);
    // The probe that follows decides whether the key was good.
    window.setTimeout(() => {
      setChecking(false);
      setKey('');
    }, 400);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Connect to Trovell</DialogTitle>
          <DialogDescription>
            This server requires an API key. It is kept in this tab&apos;s memory and is
            sent with every request.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="api-key"
              className="font-mono text-[11px] tracking-label uppercase text-muted-foreground"
            >
              API key
            </label>
            <input
              id="api-key"
              type="password"
              autoComplete="off"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              placeholder="Bearer token"
              className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 font-mono text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            />
          </div>
          <label className="flex items-start gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox"
              checked={remember}
              onChange={(event) => setRemember(event.target.checked)}
              className="mt-0.5 size-4 rounded-sm border-input"
            />
            <span>
              Keep the key for this browser session.
              <span className="mt-0.5 block text-xs">
                It is stored in this tab only, and forgotten when the tab closes.
                Leave it off and the key is forgotten when this page closes.
              </span>
            </span>
          </label>
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
          <Button type="submit" disabled={!key.trim() || checking}>
            {checking ? 'Checking…' : 'Connect'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function Topbar({ onOpenNav }: { onOpenNav?: () => void }) {
  const queryClient = useQueryClient();
  const [refreshing, setRefreshing] = React.useState(false);

  const refreshAll = async () => {
    setRefreshing(true);
    await queryClient.invalidateQueries();
    setRefreshing(false);
  };

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-background/95 px-4 backdrop-blur md:px-6">
      {onOpenNav ? (
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          onClick={onOpenNav}
          aria-label="Open navigation"
        >
          <MenuIcon />
        </Button>
      ) : null}

      <div className="flex items-center gap-2">
        <span
          aria-hidden
          className="size-1.5 rounded-sm bg-primary"
        />
        <span className="font-mono text-xs tracking-label uppercase text-foreground">
          Trovell
        </span>
      </div>

      <div className="ml-auto flex items-center gap-1.5">
        <CommandPalette />
        <Button
          variant="ghost"
          size="icon"
          onClick={refreshAll}
          aria-label="Refresh all data"
          disabled={refreshing}
        >
          <RefreshCwIcon className={refreshing ? 'animate-spin' : undefined} />
        </Button>
        <ThemeToggle />
        <ConnectionBadge />
        <ShortcutsDialog />
      </div>
    </header>
  );
}

function ShortcutsDialog() {
  const [open, setOpen] = React.useState(false);

  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable);
      if (typing) return;
      if (event.key === '?') {
        event.preventDefault();
        setOpen(true);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, []);

  const shortcuts = [
    ['⌘K / Ctrl+K', 'Open the command palette'],
    ['/', 'Focus the page’s search field'],
    ['g then o', 'Go to Overview'],
    ['g then k', 'Go to Knowledge bases'],
    ['g then d', 'Go to Documents'],
    ['g then p', 'Go to Playground'],
    ['g then r', 'Go to Observability'],
    ['⌘↵', 'Run the playground query'],
    ['R', 'Refresh the current view'],
    ['?', 'Show this list'],
  ];

  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        onClick={() => setOpen(true)}
        aria-label="Keyboard shortcuts"
      >
        <CircleHelpIcon />
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Keyboard shortcuts</DialogTitle>
          </DialogHeader>
          <dl className="flex flex-col gap-1.5">
            {shortcuts.map(([keys, description]) => (
              <div key={keys} className="flex items-baseline justify-between gap-4">
                <dt className="font-mono text-xs text-foreground">{keys}</dt>
                <dd className="text-right text-sm text-muted-foreground">{description}</dd>
              </div>
            ))}
          </dl>
        </DialogContent>
      </Dialog>
    </>
  );
}
