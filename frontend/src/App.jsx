import { useEffect } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import Footer from "./components/Footer.jsx";
import Masthead from "./components/Masthead.jsx";
import ComparePage from "./pages/ComparePage.jsx";
import HomePage from "./pages/HomePage.jsx";
import MetricsPage from "./pages/MetricsPage.jsx";
import NotFoundPage from "./pages/NotFoundPage.jsx";
import RunPage from "./pages/RunPage.jsx";

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <div className="relative flex min-h-screen flex-col">
        {/* Soft colour washes behind the glass; the graph-paper canvas on
            <body> shows through so the frozen blur has the grid to bend. */}
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0"
          style={{
            background:
              "radial-gradient(900px 520px at 12% -6%, rgba(250,204,21,0.16), transparent 60%), radial-gradient(1000px 620px at 88% 4%, rgba(96,165,250,0.14), transparent 62%), radial-gradient(820px 560px at 55% 108%, rgba(248,113,113,0.12), transparent 60%)",
          }}
        />
        <Masthead />
        <main id="main-content" className="relative mx-auto w-full max-w-[1600px] flex-1 px-4 pt-8 pb-16 sm:px-6 lg:px-10">
          <ScrollToTop />
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/runs/:runId" element={<RunPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/metrics" element={<MetricsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </main>
        <Footer />
      </div>
    </BrowserRouter>
  );
}
