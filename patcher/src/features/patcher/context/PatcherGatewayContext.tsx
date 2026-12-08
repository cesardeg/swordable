import { createContext, useContext, type ReactNode } from 'react';
import type { PatcherGateway } from '../types/patcher.types';

const PatcherGatewayContext = createContext<PatcherGateway | null>(null);

export interface PatcherGatewayProviderProps {
  readonly gateway: PatcherGateway;
  readonly children: ReactNode;
}

export function PatcherGatewayProvider({ gateway, children }: PatcherGatewayProviderProps) {
  return (
    <PatcherGatewayContext.Provider value={gateway}>{children}</PatcherGatewayContext.Provider>
  );
}

export function usePatcherGateway(): PatcherGateway {
  const gateway = useContext(PatcherGatewayContext);
  if (!gateway) {
    throw new Error('usePatcherGateway must be used within a PatcherGatewayProvider');
  }
  return gateway;
}
