import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { fetchCharacters } from "../lib/api";
import { Talk } from "./Talk";

/** The widget's iframe page. The server only lets the character's allowed origins frame it. */
export function Embed() {
  const { wid } = useParams();
  const [id, setId] = useState<string | null | undefined>(undefined);
  useEffect(() => { fetchCharacters().then((cs) => setId(cs.find((c) => c.widget_id === wid)?.id ?? null)); }, [wid]);
  if (id === undefined) return <p className="p-4 text-sm">Loading…</p>;
  if (id === null) return <p className="p-4 text-sm">This receptionist isn't available.</p>;
  return <Talk idOverride={id} embedded />;
}
