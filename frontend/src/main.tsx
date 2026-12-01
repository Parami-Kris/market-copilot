import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import "./index.css";
import App from "./App.tsx";
import ChatPage from "./pages/ChatPage.tsx";
import InstrumentPage from "./pages/InstrumentPage.tsx";
import MarketsPage from "./pages/MarketsPage.tsx";
import LearnPage from "./pages/LearnPage.tsx";
import LearnDocPage from "./pages/LearnDocPage.tsx";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />}>
          <Route index element={<MarketsPage />} />
          <Route path="ask" element={<ChatPage />} />
          <Route path="i/:symbol" element={<InstrumentPage />} />
          <Route path="learn" element={<LearnPage />} />
          <Route path="learn/:slug" element={<LearnDocPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
