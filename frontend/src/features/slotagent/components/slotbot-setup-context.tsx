"use client";

import { createContext, useContext, useEffect, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import type { ChatContext } from "../api";

const SetupContext = createContext<ChatContext | null>(null);
const SetSetupContext = createContext<Dispatch<SetStateAction<ChatContext | null>> | null>(null);

export function SlotBotSetupProvider({ children }: { children: ReactNode }) {
  const [context, setContext] = useState<ChatContext | null>(null);
  return <SetSetupContext.Provider value={setContext}><SetupContext.Provider value={context}>{children}</SetupContext.Provider></SetSetupContext.Provider>;
}

export function useSlotBotSetupContext() { return useContext(SetupContext); }

// The setup screen owns its current selections, not the global chat widget.
export function usePublishSlotBotSetup(context: ChatContext | null) {
  const setContext = useContext(SetSetupContext);
  const version = context?.agent_version_id, slot = context?.slot_id, pack = context?.pack_version_id, split = context?.split;
  useEffect(() => {
    if (!setContext) return;
    setContext(version && slot && pack ? { agent_version_id: version, slot_id: slot, pack_version_id: pack, split } : null);
    return () => setContext(null);
  }, [setContext, version, slot, pack, split]);
}
