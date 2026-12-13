import { type Dispatch, type MutableRefObject, type SetStateAction, useEffect } from "react";
import { TerminalStreamClient, type StreamEnvelope } from "../../services/ws";
import type {
  AIAnalysisEnvelope,
  AlphaSignal,
  BrokerMode,
  ChartCandlePoint,
  DNSEConnectionStatus,
  LiveAutoBotStatus,
  PortfolioSummary,
  ReplayStatus,
  RiskProfileCode,
  TradeProposal,
} from "../../types/terminal";

interface StreamHookParams {
  authChecked: boolean;
  authenticated: boolean;
  selectedSymbolRef: MutableRefObject<string>;
  timeframeRef: MutableRefObject<string>;
  budgetRef: MutableRefObject<number>;
  profileRef: MutableRefObject<RiskProfileCode>;
  oddLotRef: MutableRefObject<boolean>;
  setBrokerMode: Dispatch<SetStateAction<BrokerMode>>;
  setDnseStatus: Dispatch<SetStateAction<DNSEConnectionStatus | null>>;
  setAutoBotStatus: Dispatch<SetStateAction<LiveAutoBotStatus | null>>;
  setPortfolio: Dispatch<SetStateAction<PortfolioSummary | null>>;
  setReplay: Dispatch<SetStateAction<ReplayStatus | null>>;
  setProposals: Dispatch<SetStateAction<TradeProposal[]>>;
  setAiAnalysis: Dispatch<SetStateAction<AIAnalysisEnvelope | null>>;
  setCandles: Dispatch<SetStateAction<ChartCandlePoint[]>>;
  setSignal: Dispatch<SetStateAction<AlphaSignal | null>>;
  setWsConnected: Dispatch<SetStateAction<boolean>>;
  refreshDeskData: (forceSync?: boolean) => Promise<void>;
  refreshChartAndSignal: (sym: string, tf: string) => Promise<void>;
  refreshBudgetAdvisor: (sym: string, tf: string, budget: number, profile: RiskProfileCode, oddLot: boolean) => Promise<void>;
  notifyBanner: (text: string, tone?: "info" | "warn" | "error") => void;
}

export function useTerminalStreamEffect({
  authChecked,
  authenticated,
  selectedSymbolRef,
  timeframeRef,
  budgetRef,
  profileRef,
  oddLotRef,
  setBrokerMode,
  setDnseStatus,
  setAutoBotStatus,
  setPortfolio,
  setReplay,
  setProposals,
  setAiAnalysis,
  setCandles,
  setSignal,
  setWsConnected,
  refreshDeskData,
  refreshChartAndSignal,
  refreshBudgetAdvisor,
  notifyBanner,
}: StreamHookParams): void {
  useEffect(() => {
    if (!authChecked || !authenticated) {
      return;
    }
    const handleStreamMessage = (envelope: StreamEnvelope) => {
      if (envelope.type === "snapshot") {
        const snapMode = envelope.data["broker_mode"] as BrokerMode | undefined;
        const snapDnse = envelope.data["dnse"] as DNSEConnectionStatus | undefined;
        const snapBot = envelope.data["autobot"] as LiveAutoBotStatus | undefined;
        const snapPort = envelope.data["portfolio"] as PortfolioSummary | undefined;
        const snapReplay = envelope.data["replay"] as ReplayStatus | undefined;
        const snapProps = envelope.data["proposals"] as TradeProposal[] | undefined;
        if (snapMode) setBrokerMode(snapMode);
        if (snapDnse) setDnseStatus(snapDnse);
        if (snapBot) setAutoBotStatus(snapBot);
        if (snapPort) setPortfolio(snapPort);
        if (snapReplay) setReplay(snapReplay);
        if (snapProps) setProposals(snapProps);
        return;
      }

      if (envelope.type === "dnse_status") {
        setDnseStatus(envelope.data as unknown as DNSEConnectionStatus);
        return;
      }

      if (envelope.type === "autobot_status") {
        setAutoBotStatus(envelope.data as unknown as LiveAutoBotStatus);
        return;
      }

      if (envelope.type === "replay_status") {
        setReplay(envelope.data as unknown as ReplayStatus);
        return;
      }

      if (envelope.type === "portfolio_update") {
        setPortfolio(envelope.data as unknown as PortfolioSummary);
        return;
      }

      if (envelope.type === "ai_verdict") {
        const env = envelope.data as unknown as AIAnalysisEnvelope;
        if (env.symbol === selectedSymbolRef.current) {
          setAiAnalysis(env);
        }
        return;
      }

      if (envelope.type === "proposal_event" || envelope.type === "order_event") {
        void refreshDeskData(false);
        void refreshChartAndSignal(selectedSymbolRef.current, timeframeRef.current);
        return;
      }

      if (envelope.type === "kill_switch") {
        void refreshDeskData(false);
        notifyBanner("Trạng thái Ngắt Khẩn Cấp đã được cập nhật", "warn");
        return;
      }

      if (envelope.type === "replay_tick") {
        const payload = envelope.data;
        const repStatus = payload["replay_status"] as ReplayStatus | undefined;
        const portAfter = payload["portfolio"] as PortfolioSummary | undefined;
        const barObj = payload["bar"] as
          | {
              symbol: string;
              timeframe: string;
              ts: string;
              time: number;
              open: number;
              high: number;
              low: number;
              close: number;
              volume: number;
              ema20: number;
              ema50: number;
              atrStop: number;
            }
          | undefined;
        const sigObj = payload["signal"] as AlphaSignal | undefined;
        const aiObj = payload["ai_analysis"] as AIAnalysisEnvelope | null | undefined;

        if (repStatus) setReplay(repStatus);
        if (portAfter) setPortfolio(portAfter);

        if (barObj && barObj.symbol === selectedSymbolRef.current && barObj.timeframe === timeframeRef.current) {
          const pointTime: string | number =
            barObj.timeframe === "1D" ? barObj.ts.slice(0, 10) : barObj.time;
          const nextCandle: ChartCandlePoint = {
            time: pointTime,
            open: barObj.open,
            high: barObj.high,
            low: barObj.low,
            close: barObj.close,
            volume: barObj.volume,
            ema20: barObj.ema20,
            ema50: barObj.ema50,
            atrStopBand: barObj.atrStop,
            atrUpperBand: null,
          };
          setCandles((prev) => {
            const last = prev[prev.length - 1];
            if (last && String(last.time) === String(nextCandle.time)) {
              return [...prev.slice(0, -1), nextCandle];
            }
            return [...prev, nextCandle];
          });
          if (sigObj) setSignal(sigObj);
          if (aiObj !== undefined) setAiAnalysis(aiObj);
          void refreshBudgetAdvisor(
            selectedSymbolRef.current,
            timeframeRef.current,
            budgetRef.current,
            profileRef.current,
            oddLotRef.current,
          );
        }

        if (payload["proposal"] || payload["auto_order"] || payload["protective_order"]) {
          void refreshDeskData(false);
        }
      }
    };

    const stream = new TerminalStreamClient(handleStreamMessage, setWsConnected);
    stream.connect();
    return () => stream.disconnect();
  }, [authChecked, authenticated, notifyBanner, refreshBudgetAdvisor, refreshChartAndSignal, refreshDeskData]);
}
