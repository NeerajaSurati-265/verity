import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Backoffice } from "./pages/Backoffice";
import { Dashboard } from "./pages/Dashboard";
import { Developers } from "./pages/Developers";
import { TryMe } from "./pages/TryMe";
import { Embed } from "./pages/Embed";
import { HowItsBuilt } from "./pages/HowItsBuilt";
import { Landing } from "./pages/Landing";
import { Home } from "./pages/Home";
import { Talk } from "./pages/Talk";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/how-its-built" element={<HowItsBuilt />} />
        <Route path="/play" element={<Home />} />
        <Route path="/talk/:id" element={<Talk />} />
        <Route path="/backoffice" element={<Backoffice />} />
        <Route path="/developers" element={<Developers />} />
        <Route path="/try-me" element={<TryMe />} />
        <Route path="/dashboard/:slug" element={<Dashboard />} />
        <Route path="/embed/:wid" element={<Embed />} />
        <Route path="/backoffice/:slug" element={<Backoffice />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
