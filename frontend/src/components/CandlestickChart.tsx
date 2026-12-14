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
import { useThemeMode } from "../utils/theme";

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
  const { theme } = useThemeMode();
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
      height: el.clientHeight || 420,
      layout: {
        background: { type: ColorType.Solid, color: "#ffffff" },
        textColor: "#666d68",
        fontFamily: "Geist, -apple-system, BlinkMacSystemFont, sans-serif",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#f1f3f0" },
        horzLines: { color: "#ecefe9" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#666d68", width: 1, style: LineStyle.Dashed },
        horzLine: { color: "#666d68", width: 1, style: LineStyle.Dashed },
      },
      rightPriceScale: {
        borderColor: "#e5e7e3",
        scaleMargins: { top: 0.08, bottom: 0.22 },
      },
      timeScale: {
        borderColor: "#e5e7e3",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#1f7a43",
      downColor: "#c63e37",
      borderUpColor: "#1f7a43",
      borderDownColor: "#c63e37",
      wickUpColor: "#1f7a43",
      wickDownColor: "#c63e37",
      priceFormat: { type: "price", precision: 0, minMove: 10 },
    });

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });

    const ema20Series = chart.addLineSeries({
      color: "#2a332e",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const ema50Series = chart.addLineSeries({
      color: "#8ab042",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const atrStopSeries = chart.addLineSeries({
      color: "#c48424",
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
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const ema20Series = ema20SeriesRef.current;
    const ema50Series = ema50SeriesRef.current;
    if (!chart || !candleSeries || !ema20Series || !ema50Series) {
      return;
    }
    const applyTheme = (isDark: boolean) => {
      chart.applyOptions({
        layout: {
          background: { type: ColorType.Solid, color: isDark ? "#151918" : "#ffffff" },
          textColor: isDark ? "#939e97" : "#666d68",
        },
        grid: {
          vertLines: { color: isDark ? "#1d2321" : "#f1f3f0" },
          horzLines: { color: isDark ? "#202724" : "#ecefe9" },
        },
        rightPriceScale: { borderColor: isDark ? "#262d2a" : "#e5e7e3" },
        timeScale: { borderColor: isDark ? "#262d2a" : "#e5e7e3" },
      });
      candleSeries.applyOptions({
        upColor: isDark ? "#52bd78" : "#1f7a43",
        downColor: isDark ? "#e36862" : "#c63e37",
        borderUpColor: isDark ? "#52bd78" : "#1f7a43",
        borderDownColor: isDark ? "#e36862" : "#c63e37",
        wickUpColor: isDark ? "#52bd78" : "#1f7a43",
        wickDownColor: isDark ? "#e36862" : "#c63e37",
      });
      ema20Series.applyOptions({ color: isDark ? "#d8e0db" : "#2a332e" });
      ema50Series.applyOptions({ color: isDark ? "#b8d463" : "#8ab042" });
    };

    applyTheme(theme === "dark");

    const onSyncTheme = () => {
      applyTheme(document.documentElement.dataset.theme === "dark");
    };
    window.addEventListener("alphavn-theme-change", onSyncTheme);
    return () => {
      window.removeEventListener("alphavn-theme-change", onSyncTheme);
    };
  }, [theme]);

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
      color: c.close >= c.open ? "rgba(82, 189, 120, 0.25)" : "rgba(227, 104, 98, 0.24)",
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

  return <div ref={containerRef} className="h-[380px] w-full sm:h-[430px]" />;
}
