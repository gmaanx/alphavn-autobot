import { useEffect, useRef } from "react";
import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import type { ChartCandlePoint, ChartExecutionMarker } from "../types/terminal";

interface CandlestickChartProps {
  candles: ChartCandlePoint[];
  markers: ChartExecutionMarker[];
  showEma: boolean;
  showAtrStop: boolean;
  showMarkers: boolean;
}

export function CandlestickChart({
  candles,
  markers,
  showEma,
  showAtrStop,
  showMarkers,
}: CandlestickChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const ema20SeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const ema50SeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const atrStopSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) {
      return;
    }

    const chart = createChart(el, {
      width: el.clientWidth,
      height: el.clientHeight || 430,
      layout: {
        background: { type: ColorType.Solid, color: "#10141b" },
        textColor: "#8b98ab",
        fontFamily: "JetBrains Mono, SFMono-Regular, Consolas, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#181f2c" },
        horzLines: { color: "#181f2c" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#364359", width: 1, style: LineStyle.Dashed },
        horzLine: { color: "#364359", width: 1, style: LineStyle.Dashed },
      },
      rightPriceScale: {
        borderColor: "#1f2735",
        scaleMargins: { top: 0.08, bottom: 0.25 },
      },
      timeScale: {
        borderColor: "#1f2735",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
      priceFormat: { type: "price", precision: 0, minMove: 10 },
    });

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    const ema20Series = chart.addLineSeries({
      color: "#38bdf8",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const ema50Series = chart.addLineSeries({
      color: "#a78bfa",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const atrStopSeries = chart.addLineSeries({
      color: "#f59e0b",
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    volumeSeriesRef.current = volumeSeries;
    ema20SeriesRef.current = ema20Series;
    ema50SeriesRef.current = ema50Series;
    atrStopSeriesRef.current = atrStopSeries;

    const resizeObserver = new ResizeObserver((entries) => {
      const first = entries[0];
      if (first && chartRef.current) {
        const { width, height } = first.contentRect;
        if (width > 0 && height > 0) {
          chartRef.current.applyOptions({ width, height });
        }
      }
    });
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const candleSeries = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    const ema20Series = ema20SeriesRef.current;
    const ema50Series = ema50SeriesRef.current;
    const atrStopSeries = atrStopSeriesRef.current;
    if (!candleSeries || !volumeSeries || !ema20Series || !ema50Series || !atrStopSeries) {
      return;
    }

    const ohlcData = candles.map((c) => ({
      time: c.time as Time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }));
    candleSeries.setData(ohlcData);

    const volData = candles.map((c) => ({
      time: c.time as Time,
      value: c.volume,
      color: c.close >= c.open ? "rgba(16, 185, 129, 0.32)" : "rgba(239, 68, 68, 0.32)",
    }));
    volumeSeries.setData(volData);

    if (showEma) {
      ema20Series.setData(
        candles
          .filter((c): c is ChartCandlePoint & { ema20: number } => c.ema20 !== null)
          .map((c) => ({ time: c.time as Time, value: c.ema20 })),
      );
      ema50Series.setData(
        candles
          .filter((c): c is ChartCandlePoint & { ema50: number } => c.ema50 !== null)
          .map((c) => ({ time: c.time as Time, value: c.ema50 })),
      );
    } else {
      ema20Series.setData([]);
      ema50Series.setData([]);
    }

    if (showAtrStop) {
      atrStopSeries.setData(
        candles
          .filter((c): c is ChartCandlePoint & { atrStopBand: number } => c.atrStopBand !== null)
          .map((c) => ({ time: c.time as Time, value: c.atrStopBand })),
      );
    } else {
      atrStopSeries.setData([]);
    }

    if (showMarkers && markers.length > 0) {
      const sortedMarkers: SeriesMarker<Time>[] = [...markers]
        .sort((a, b) => String(a.time).localeCompare(String(b.time)))
        .map((m) => ({
          time: m.time as Time,
          position: m.position,
          color: m.color,
          shape: m.shape,
          text: m.text,
        }));
      candleSeries.setMarkers(sortedMarkers);
    } else {
      candleSeries.setMarkers([]);
    }
  }, [candles, markers, showEma, showAtrStop, showMarkers]);

  return <div ref={containerRef} className="h-[390px] w-full sm:h-[440px]" />;
}
