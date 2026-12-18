// Test stand-in for vite-plugin-pwa's virtual "virtual:pwa-register/react" module (vitest.config.ts aliases it here).
export const pwaState: {
  needRefresh: boolean;
  updated: boolean[];
  registered: ((url: string, registration?: { update: () => Promise<void> }) => void) | undefined;
} = { needRefresh: false, updated: [], registered: undefined };

export function useRegisterSW(options?: { onRegisteredSW?: (url: string, registration?: { update: () => Promise<void> }) => void }) {
  pwaState.registered = options?.onRegisteredSW;
  return {
    needRefresh: [pwaState.needRefresh, () => undefined] as const,
    offlineReady: [false, () => undefined] as const,
    updateServiceWorker: async (reload?: boolean) => {
      pwaState.updated.push(Boolean(reload));
    },
  };
}
