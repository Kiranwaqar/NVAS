// Shared hover-box (tooltip) settings for the Recharts charts.

export const tooltipStyle = {
  background: "var(--color-popover)",
  border: "1px solid var(--color-border)",
  borderRadius: 12,
  fontSize: 12,
  color: "var(--color-foreground)",
};

// Everything a chart's hover box needs. Recharts draws each item's text in
// the series colour, or black when a pie slice gives none, which was
// unreadable on the dark box, so the text colours are set explicitly.
export const tooltipProps = {
  contentStyle: tooltipStyle,
  itemStyle: { color: "var(--color-foreground)" },
  labelStyle: { color: "var(--color-muted-foreground)" },
  cursor: { fill: "var(--color-foreground)", fillOpacity: 0.06 },
};
