import * as ChartJs from "chart.js";

declare global {
  // eslint-disable-next-line no-var
  var Chart: typeof ChartJs.Chart | undefined;
}

/**
 * The engine draws charts with the Chart.js it finds on the page, and stops altogether at
 * the first chart in view without it. It expects the complete script build, where the parts
 * (`Chart.BarController`…) hang on the class; the module build has them side by side.
 */
export function provideCharts() {
  if (globalThis.Chart) return;
  ChartJs.Chart.register(...ChartJs.registerables);
  globalThis.Chart = Object.assign(ChartJs.Chart, ChartJs);
}
