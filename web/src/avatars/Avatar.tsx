import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useState } from "react";
import { LOOKS, type AvatarMood } from "./config";

interface Props { id: string; mood: AvatarMood; level?: number; size?: number; signature?: boolean }

/** Layered SVG avatar: body, head, hair, face, accessory. The mouth follows the audio level while
 *  talking; eyes blink; small mood changes (lean, brows, smile); a signature move now and then. */
export function Avatar({ id, mood, level = 0, size = 220, signature = false }: Props) {
  const L = LOOKS[id] ?? LOOKS.verity;
  const reduce = useReducedMotion();
  const [blink, setBlink] = useState(false);
  useEffect(() => {
    if (reduce) return;
    let t: ReturnType<typeof setTimeout>;
    const loop = () => {
      t = setTimeout(() => { setBlink(true); setTimeout(() => setBlink(false), 140); loop(); }, 2600 + Math.random() * 2400);
    };
    loop();
    return () => clearTimeout(t);
  }, [reduce]);

  const open = mood === "talking" ? Math.min(1, level * 1.6) : 0;
  const smile = mood === "happy" ? 1 : mood === "confused" ? -0.6 : 0.35;
  const lean = mood === "listening" ? 4 : mood === "thinking" ? -3 : 0;
  const browTilt = mood === "confused" ? 8 : mood === "listening" ? -3 : 0;
  const eyeY = mood === "thinking" ? -3 : 0;
  const bob = reduce ? {} : { y: mood === "idle" ? [0, -2, 0] : 0 };

  return (
    <motion.svg viewBox="0 0 200 220" width={size} height={size * 1.1} role="img" aria-label={`${L.label} (${mood})`}
      data-mood={mood} animate={bob} transition={{ duration: 3.2, repeat: Infinity, ease: "easeInOut" }}>
      {/* body */}
      <path d={`M30 220 C34 170 62 152 100 152 C138 152 166 170 170 220 Z`} fill={L.outfit} />
      <path d="M86 152 L100 176 L114 152" fill="none" stroke={L.outfitTrim} strokeWidth={5} strokeLinejoin="round" />
      <rect x={90} y={136} width={20} height={22} rx={8} fill={L.skinShade} />
      <motion.g animate={{ rotate: lean }} style={{ originX: "100px", originY: "150px" }} transition={{ type: "spring", stiffness: 120, damping: 14 }}>
        <Hair look={L} back />
        {/* head */}
        <ellipse cx={100} cy={92} rx={46} ry={52} fill={L.skin} />
        <ellipse cx={56} cy={96} rx={7} ry={11} fill={L.skinShade} />
        <ellipse cx={144} cy={96} rx={7} ry={11} fill={L.skinShade} />
        <Hair look={L} />
        {/* brows */}
        <g stroke={L.hair} strokeWidth={4} strokeLinecap="round">
          <line x1={74} y1={74 + eyeY} x2={90} y2={72 + eyeY - browTilt / 3} transform={`rotate(${-browTilt} 82 73)`} />
          <line x1={110} y1={72 + eyeY} x2={126} y2={74 + eyeY} transform={`rotate(${browTilt / 2} 118 73)`} />
        </g>
        {/* eyes */}
        <g fill={L.eyes}>
          <ellipse cx={82} cy={90 + eyeY} rx={5.5} ry={blink ? 0.8 : 6.5} />
          <ellipse cx={118} cy={90 + eyeY} rx={5.5} ry={blink ? 0.8 : 6.5} />
        </g>
        <circle cx={84} cy={88 + eyeY} r={1.6} fill="#fff" opacity={blink ? 0 : 0.9} />
        <circle cx={120} cy={88 + eyeY} r={1.6} fill="#fff" opacity={blink ? 0 : 0.9} />
        {/* nose + cheeks */}
        <path d="M100 96 Q96 108 101 110" fill="none" stroke={L.skinShade} strokeWidth={3} strokeLinecap="round" />
        <circle cx={72} cy={110} r={7} fill="#E77B6A" opacity={0.18} />
        <circle cx={128} cy={110} r={7} fill="#E77B6A" opacity={0.18} />
        {/* mouth: smile curve plus an opening that follows the voice */}
        <path d={`M86 ${121 - smile * 2} Q100 ${121 + smile * 8} 114 ${121 - smile * 2}`} fill="none" stroke="#7A3B2E" strokeWidth={3.5} strokeLinecap="round" />
        <ellipse cx={100} cy={124} rx={8 + open * 3} ry={open * 8} fill="#5B2620" />
        {mood === "thinking" && !reduce && <ThinkingDots color={L.outfitTrim} />}
        <Accessory look={L} />
      </motion.g>
      {signature && !reduce && <Signature look={L} />}
    </motion.svg>
  );
}

function Hair({ look: L, back = false }: { look: typeof LOOKS.verity; back?: boolean }) {
  const c = L.hair;
  switch (L.hairStyle) {
    case "bun":
      return back ? <circle cx={100} cy={36} r={20} fill={c} />
        : <path d="M54 88 C52 48 76 34 100 34 C124 34 148 48 146 88 C138 66 122 56 100 56 C78 56 62 66 54 88 Z" fill={c} />;
    case "curls":
      return back ? <g fill={c}>{[52, 70, 130, 148].map((x) => <circle key={x} cx={x} cy={112} r={16} />)}</g>
        : <g fill={c}>{[60, 76, 92, 108, 124, 140].map((x, i) => <circle key={x} cx={x} cy={52 + (i % 2) * 6} r={15} />)}</g>;
    case "braid":
      return back ? <g fill={c}><path d="M128 110 C150 140 146 170 138 196" stroke={c} strokeWidth={14} fill="none" strokeLinecap="round" /></g>
        : <path d="M54 92 C50 50 76 36 100 36 C130 36 150 52 146 92 C140 70 120 58 96 60 C76 62 62 72 54 92 Z" fill={c} />;
    case "slick":
      return back ? null : <path d="M56 80 C58 46 82 38 104 38 C128 38 146 52 144 80 C134 60 112 54 90 56 C76 58 64 66 56 80 Z" fill={c} />;
    case "bob":
      return back ? <path d="M50 92 C46 46 74 32 100 32 C126 32 154 46 150 92 L150 128 C142 138 132 138 128 130 L72 130 C68 138 58 138 50 128 Z" fill={c} />
        : <path d="M54 96 C50 50 76 36 100 36 C128 36 150 50 146 96 C142 76 132 64 112 58 C96 70 72 72 54 96 Z" fill={c} />;
    case "cap":
      return back ? null : <g>
        <path d="M54 76 C56 44 80 34 100 34 C122 34 146 44 146 76 Z" fill={L.outfitTrim} />
        <path d="M100 72 C126 70 158 72 168 80 C150 84 120 82 100 80 Z" fill={L.outfitTrim} opacity={0.85} />
        <path d="M58 84 C60 78 64 76 70 76 L70 92 Z" fill={c} />
      </g>;
  }
}

function Accessory({ look: L }: { look: typeof LOOKS.verity }) {
  switch (L.accessory) {
    case "glasses":
      return <g fill="none" stroke="#3A2A22" strokeWidth={2.5}>
        <circle cx={82} cy={90} r={12} /><circle cx={118} cy={90} r={12} /><line x1={94} y1={90} x2={106} y2={90} />
      </g>;
    case "bandana":
      return <path d="M54 66 C70 52 130 52 146 66 L146 74 C130 62 70 62 54 74 Z" fill={L.outfitTrim} />;
    case "toothpin":
      return <g transform="translate(64 180)"><path d="M0 0 C0 -8 12 -8 12 0 C12 8 9 14 6 10 C3 14 0 8 0 0 Z" fill="#fff" stroke={L.outfitTrim} strokeWidth={1.5} /></g>;
    case "bowtie":
      return <g transform="translate(100 150)" fill={L.outfitTrim}><path d="M0 0 L-16 -9 L-16 9 Z" /><path d="M0 0 L16 -9 L16 9 Z" /><circle r={4} /></g>;
    case "headset":
      return <g fill="none" stroke="#3B2A44" strokeWidth={4} strokeLinecap="round">
        <path d="M54 90 C50 40 78 26 100 26 C122 26 150 40 146 90" />
        <rect x={48} y={86} width={11} height={22} rx={5} fill={L.outfitTrim} stroke="none" />
        <rect x={141} y={86} width={11} height={22} rx={5} fill={L.outfitTrim} stroke="none" />
        <path d="M54 108 C56 128 70 134 82 134" strokeWidth={2.5} /><circle cx={84} cy={134} r={3} fill="#3B2A44" stroke="none" />
      </g>;
    case "screwdriver":
      return null;
  }
}

function ThinkingDots({ color }: { color: string }) {
  return <g>{[0, 1, 2].map((i) => (
    <motion.circle key={i} cx={150 + i * 12} cy={40} r={4} fill={color}
      animate={{ opacity: [0.2, 1, 0.2] }} transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.2 }} />
  ))}</g>;
}

/** Each character's signature move (shown now and then on the card and during idle moments). */
function Signature({ look: L }: { look: typeof LOOKS.verity }) {
  const t = { duration: 1.4, repeat: Infinity, repeatDelay: 6 };
  switch (L.signature) {
    case "pizza":
      return <motion.g initial={{ y: 0 }} animate={{ y: [0, -26, 0], rotate: [0, 200, 360] }} transition={t} style={{ originX: "170px", originY: "170px" }}>
        <path d="M156 176 L184 176 L170 150 Z" fill="#F2B134" stroke="#B83A2B" strokeWidth={2} />
        <circle cx={168} cy={168} r={2.5} fill="#B83A2B" /><circle cx={174} cy={170} r={2.5} fill="#B83A2B" />
      </motion.g>;
    case "sparkle":
      return <motion.path d="M168 140 l4 10 l10 4 l-10 4 l-4 10 l-4 -10 l-10 -4 l10 -4 Z" fill="#fff" stroke="#F28C8C"
        animate={{ scale: [0, 1.2, 0], opacity: [0, 1, 0] }} transition={t} style={{ originX: "168px", originY: "154px" }} />;
    case "bow":
      return null;   // Alistair's bow is the listening lean, done with dignity
    case "ring":
      return <motion.g fill="none" stroke={L.outfitTrim} strokeWidth={3} strokeLinecap="round" animate={{ opacity: [0, 1, 0] }} transition={t}>
        <path d="M160 84 q8 12 0 24" /><path d="M168 78 q12 18 0 36" />
      </motion.g>;
    case "spin":
      return <motion.g animate={{ rotate: [0, 360] }} transition={t} style={{ originX: "168px", originY: "176px" }}>
        <rect x={164} y={150} width={8} height={30} rx={3} fill="#EF8354" /><rect x={166.5} y={180} width={3} height={18} fill="#9AA0A6" />
      </motion.g>;
    case "clipboard":
      return <motion.g animate={{ rotate: [0, -8, 0] }} transition={t} style={{ originX: "170px", originY: "190px" }}>
        <rect x={152} y={160} width={30} height={40} rx={3} fill="#F3EFE6" stroke="#2F5D50" strokeWidth={2} />
        <line x1={158} y1={172} x2={176} y2={172} stroke="#2F5D50" strokeWidth={2} />
        <line x1={158} y1={180} x2={172} y2={180} stroke="#2F5D50" strokeWidth={2} />
      </motion.g>;
  }
}
