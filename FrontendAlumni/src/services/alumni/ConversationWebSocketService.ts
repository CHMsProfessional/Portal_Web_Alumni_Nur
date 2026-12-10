import { ChatSocket } from "./ChatSocket";
import type { MensajeConversacion } from "../../models/Comunidad/MensajeConversacion";
export type { ConversationStatusEvent } from "./ChatSocket";

export default class ConversationWebSocketService extends ChatSocket<MensajeConversacion> {
    constructor() { super("conversacion"); }
}
