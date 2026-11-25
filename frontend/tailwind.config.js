export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#0a0c10",
        panel: "#10141b",
        elevated: "#161b24",
        hairline: "#1f2735",
        ink: "#e6edf5",
        muted: "#8b98ab",
        subtle: "#596577",
        gain: "#10b981",
        loss: "#ef4444",
        warn: "#f59e0b"
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "SFMono-Regular", "Consolas", "Liberation Mono", "monospace"]
      }
    }
  },
  plugins: []
};
