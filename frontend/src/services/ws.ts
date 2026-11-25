export interface StreamEnvelope {
  type: string;
  ts: string;
  data: Record<string, unknown>;
}

export class TerminalStreamClient {
  private socket: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private pingTimer: number | null = null;
  private disposed = false;
  private readonly onMessage: (msg: StreamEnvelope) => void;
  private readonly onConnectionChange: (connected: boolean) => void;

  constructor(
    onMessage: (msg: StreamEnvelope) => void,
    onConnectionChange: (connected: boolean) => void,
  ) {
    this.onMessage = onMessage;
    this.onConnectionChange = onConnectionChange;
  }

  connect(): void {
    this.disposed = false;
    this.openSocket();
  }

  private openSocket(): void {
    if (this.disposed) {
      return;
    }
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    let tokenQuery = "";
    try {
      const savedTok = window.sessionStorage.getItem("alphavn_cloud_token") ?? "";
      if (savedTok) {
        tokenQuery = `?token=${encodeURIComponent(savedTok)}`;
      }
    } catch {
      tokenQuery = "";
    }
    const wsUrl = `${protocol}${String.fromCharCode(47, 47)}${window.location.host}/ws/stream${tokenQuery}`;
    const ws = new WebSocket(wsUrl);
    this.socket = ws;

    ws.onopen = () => {
      this.onConnectionChange(true);
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
      }
      this.pingTimer = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send("ping");
        }
      }, 20_000);
    };

    ws.onmessage = (ev: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(ev.data) as StreamEnvelope;
        this.onMessage(parsed);
      } catch {
        return;
      }
    };

    ws.onclose = () => {
      this.onConnectionChange(false);
      if (this.pingTimer !== null) {
        window.clearInterval(this.pingTimer);
        this.pingTimer = null;
      }
      if (!this.disposed) {
        this.reconnectTimer = window.setTimeout(() => this.openSocket(), 2500);
      }
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  disconnect(): void {
    this.disposed = true;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.socket !== null) {
      this.socket.close();
      this.socket = null;
    }
  }
}
