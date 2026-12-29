import { useEffect, useRef } from "react";

const SLACK = 24;      // px: a finger that trembles at the edge is still on the button
interface Props { pressed: boolean; disabled: boolean; intro: string; hint: boolean; press(down: boolean): void }

/** The main control of a call: sound is sent only while it is down. Lifting the finger, or sliding it off, releases it. */
export function HoldButton({ pressed, disabled, intro, hint, press }: Props) {
  const button = useRef<HTMLButtonElement>(null);
  const held = useRef<{ id: number; box: DOMRect } | null>(null);      // the box as it was when pressed: the page may move under a finger that does not
  useEffect(() => {                                                     // a long press must not select text or open a menu; React's own touch listeners cannot prevent it
    const b = button.current!, stop = (e: Event) => { if (e.cancelable) e.preventDefault(); };
    b.addEventListener("touchstart", stop, { passive: false });
    return () => b.removeEventListener("touchstart", stop);
  }, []);
  const up = (e: React.PointerEvent) => { if (held.current?.id === e.pointerId) { held.current = null; press(false); } };
  return (
    <div className="relative w-full">
      {hint && <p role="status" data-testid="tap-hint" className="absolute bottom-full inset-x-0 mb-2 mx-auto w-fit z-10 rounded-xl px-4 py-2 text-base font-semibold bg-[var(--color-ink)] text-white shadow-lg">
        Hold the button while you speak</p>}
      <button ref={button} type="button" data-hold data-testid="hold" disabled={disabled} aria-pressed={pressed}
        style={{ background: pressed ? "var(--color-block)" : "var(--c-primary)", touchAction: "none", userSelect: "none", WebkitUserSelect: "none", WebkitTouchCallout: "none" }}
        onPointerDown={(e) => {
          if (e.button !== 0 || held.current) return;
          held.current = { id: e.pointerId, box: e.currentTarget.getBoundingClientRect() };
          e.currentTarget.setPointerCapture?.(e.pointerId);
          press(true);
        }}
        onPointerMove={(e) => {
          const b = held.current?.box;
          if (b && (e.clientX < b.left - SLACK || e.clientX > b.right + SLACK || e.clientY < b.top - SLACK || e.clientY > b.bottom + SLACK)) up(e);
        }}
        onPointerUp={up} onPointerCancel={up} onLostPointerCapture={up} onContextMenu={(e) => e.preventDefault()}
        className={`w-full rounded-full px-5 py-4 text-white text-xl 2xl:text-2xl font-bold leading-tight shadow-md disabled:opacity-60 ${pressed ? "ring-4 ring-[var(--c-accent)]" : ""}`}>
        {disabled ? intro : pressed ? "Listening… release to send" : <>Hold to talk<span className="hidden [@media(hover:hover)]:inline text-base font-semibold"> (or hold the space bar)</span></>}
      </button>
    </div>
  );
}
