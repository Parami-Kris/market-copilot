import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import "./index.css";
import App from "./App.tsx";
import ChatPage from "./pages/ChatPage.tsx";
import LearnPage from "./pages/LearnPage.tsx";
import LearnDocPage from "./pages/LearnDocPage.tsx";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />}>
          <Route index element={<ChatPage />} />
          <Route path="learn" element={<LearnPage />} />
          <Route path="learn/:slug" element={<LearnDocPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
