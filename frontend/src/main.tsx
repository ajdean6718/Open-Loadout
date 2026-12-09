import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import "./board.css";
import "./reel.css";
import "./setup.css";
import "./settings.css";
import { App } from "./App";
import { connect } from "./lib/store";

connect();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
