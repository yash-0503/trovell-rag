'use client';

import * as React from 'react';

import { ApiError, api, forgetApiKey, getApiKey, setApiKey } from '@/lib/api/client';

export type ConnectionState = 'probing' | 'open' | 'key-required' | 'unreachable';

export interface Connection {
  state: ConnectionState;
  /** Whether the server has an API key at all. Without one, every
   *  endpoint is open, and the dashboard says so rather than letting
   *  the reader assume it is protected. */
  authRequired: boolean;
  /** Whether the key is kept across a reload of this tab. */
  remembered: boolean;
  setKey: (key: string, remember: boolean) => void;
  clearKey: () => void;
  /** Re-run the probe. */
  refresh: () => void;
}

const ConnectionContext = React.createContext<Connection | null>(null);

export function useConnection(): Connection {
  const connection = React.useContext(ConnectionContext);
  if (!connection) {
    throw new Error('useConnection must be used inside a ConnectionProvider');
  }
  return connection;
}

export function ConnectionProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = React.useState<ConnectionState>('probing');
  const [authRequired, setAuthRequired] = React.useState(false);
  const [remembered, setRemembered] = React.useState(false);
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;

    (async () => {
      // The state moves to 'probing' from inside the async
      // function, not synchronously in the effect body: a state
      // update in the effect body causes a cascading render, and the
      // probe is about to change the state anyway.
      setState('probing');
      try {
        const health = await api.health();
        if (cancelled) return;
        setAuthRequired(health.auth_required);
        // The server says whether a key is needed. If it does not
        // need one, the app works without one and says so — a server
        // with no key looks exactly like a server with a key we have
        // not been given yet, and the difference matters.
        if (!health.auth_required) {
          setState('open');
          return;
        }
        // A key is required. Whether we have a usable one is decided
        // by trying it.
        if (!getApiKey()) {
          setState('key-required');
          return;
        }
        try {
          await api.overview();
          if (!cancelled) setState('open');
        } catch (error) {
          if (cancelled) return;
          if (error instanceof ApiError && error.isUnauthorized) {
            setState('key-required');
            return;
          }
          setState('unreachable');
        }
      } catch {
        if (!cancelled) setState('unreachable');
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [nonce]);

  const setKey = React.useCallback((key: string, remember: boolean) => {
    // The key is used for this page either way. `remember` decides
    // whether it also survives a reload of this tab.
    setApiKey(key, remember);
    setRemembered(remember);
    setNonce((value) => value + 1);
  }, []);

  const clearKey = React.useCallback(() => {
    forgetApiKey();
    setRemembered(false);
    setNonce((value) => value + 1);
  }, []);

  const value = React.useMemo<Connection>(
    () => ({
      state,
      authRequired,
      remembered,
      setKey,
      clearKey,
      refresh: () => setNonce((n) => n + 1),
    }),
    [state, authRequired, remembered, setKey, clearKey],
  );

  return <ConnectionContext.Provider value={value}>{children}</ConnectionContext.Provider>;
}
