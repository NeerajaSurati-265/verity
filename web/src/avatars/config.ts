/** Invented characters, drawn from simple shapes (no likeness of any real person). */
export interface AvatarLook {
  skin: string; skinShade: string; hair: string; hairStyle: "bun" | "curls" | "braid" | "slick" | "cap" | "bob";
  outfit: string; outfitTrim: string; eyes: string;
  accessory: "glasses" | "bandana" | "toothpin" | "bowtie" | "screwdriver" | "headset";
  signature: "clipboard" | "pizza" | "sparkle" | "bow" | "spin" | "ring";
  label: string;
}

export const LOOKS: Record<string, AvatarLook> = {
  verity: { skin: "#C98E6B", skinShade: "#B07856", hair: "#2B1D16", hairStyle: "bun", outfit: "#2F5D50",
            outfitTrim: "#D9A441", eyes: "#2B1D16", accessory: "glasses", signature: "clipboard",
            label: "Verity, a receptionist with round glasses and her hair in a bun" },
  gina: { skin: "#E8B996", skinShade: "#D49E7A", hair: "#5A2E1B", hairStyle: "curls", outfit: "#B83A2B",
          outfitTrim: "#F2B134", eyes: "#3A2418", accessory: "bandana", signature: "pizza",
          label: "Gina, a cheerful pizzeria host with curly hair and a yellow bandana" },
  meera: { skin: "#B97A57", skinShade: "#A2674A", hair: "#1E1512", hairStyle: "braid", outfit: "#2A7F8F",
           outfitTrim: "#F28C8C", eyes: "#1E1512", accessory: "toothpin", signature: "sparkle",
           label: "Meera, a calm clinic receptionist in teal scrubs with a long braid" },
  alistair: { skin: "#EBC7A8", skinShade: "#D9AE8C", hair: "#8C8C8C", hairStyle: "slick", outfit: "#1F3A5F",
              outfitTrim: "#C9A227", eyes: "#2A2A2A", accessory: "bowtie", signature: "bow",
              label: "Alistair, a silver-haired butler in a navy tailcoat and gold bow tie" },
  max: { skin: "#D8A27E", skinShade: "#C18866", hair: "#C46A2B", hairStyle: "cap", outfit: "#2D3142",
         outfitTrim: "#EF8354", eyes: "#2A2A2A", accessory: "screwdriver", signature: "spin",
         label: "Max, a laid-back repair tech in an orange cap with a screwdriver" },
  kiran: { skin: "#C48A62", skinShade: "#AD754F", hair: "#231814", hairStyle: "bob", outfit: "#7A3E8E",
           outfitTrim: "#E8A33D", eyes: "#231814", accessory: "headset", signature: "ring",
           label: "Kiran, a calm caller with a short bob, a purple kurta and a headset" },
};

export type AvatarMood = "idle" | "listening" | "thinking" | "talking" | "happy" | "confused";
