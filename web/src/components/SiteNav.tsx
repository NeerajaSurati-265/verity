import { NavLink } from "react-router-dom";

const LINKS = [["/play", "Demo"], ["/try-me", "Try me"], ["/how-its-built", "How it's built"], ["/developers", "Developers"]];

export function SiteNav() {
  return (
    <nav aria-label="Main" className="max-w-6xl mx-auto px-5 pt-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
      <NavLink to="/" className="font-display text-xl">Verity</NavLink>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        {LINKS.map(([to, t]) => (
          <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "underline underline-offset-4 font-semibold" : "hover:underline underline-offset-4")}>{t}</NavLink>
        ))}
      </div>
    </nav>
  );
}
