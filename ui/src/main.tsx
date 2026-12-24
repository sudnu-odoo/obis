import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import DiagramWindow from "./DiagramWindow";
import type { DiagramTarget } from "./lib/types";
import "@fontsource-variable/geist/wght.css";
import "@fontsource-variable/geist/wght-italic.css";
import "./styles.css";
// Before Excalidraw draws anything: WebKitGTK lacks the canvas filter it needs in dark mode.
import "./lib/canvasImageFilter";

declare global {
  interface Window {
    /** Set when this page is the separate diagram window. */
    __DIAGRAM_SESSION__?: DiagramTarget;
  }
}

const diagramParam = new URLSearchParams(window.location.search).get("diagram");
const diagram =
  window.__DIAGRAM_SESSION__ ?? (diagramParam ? (JSON.parse(diagramParam) as DiagramTarget) : undefined);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>{diagram ? <DiagramWindow initial={diagram} /> : <App />}</React.StrictMode>,
);
