import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Home } from "./pages/Home";
import { Talk } from "./pages/Talk";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/play" element={<Home />} />
        <Route path="/talk/:id" element={<Talk />} />
        <Route path="*" element={<Navigate to="/play" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
