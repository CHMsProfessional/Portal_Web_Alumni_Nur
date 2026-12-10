import { ChatSocket } from "./ChatSocket";
import type { MensajeComunidad } from "../../models/Comunidad/MensajeComunidad";

export class ComunidadWebSocketService extends ChatSocket<MensajeComunidad> {
    constructor() { super("comunidad"); }
}
