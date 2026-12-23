import type { ChatEvent } from "./ChatEvent";

export type ChatEventPayload = { sessionId: string, event: ChatEvent, };
