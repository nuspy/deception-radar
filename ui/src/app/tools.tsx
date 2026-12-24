// L'elenco di tutte le funzioni, per il cruscotto e per il menu a tendina.
export interface Tool { id: string; href: string; name: string; short: string; group: string; text: string; icon: string }

export const TOOLS: Tool[] = [
  { id: "radar", href: "#/radar", name: "Deception radar", short: "Radar", group: "People speaking",
    text: "Face and voice against the person's own baseline, with lip reading.",
    icon: "M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l7-7" },
  { id: "lips", href: "#/lips", name: "Lip reading", short: "Lips", group: "People speaking",
    text: "What the lips say, on its own: no deception analysis.",
    icon: "M3 12c3-4 6-5 9-3 3-2 6-1 9 3-3 4-6 6-9 6s-6-2-9-6zm0 0h18" },
  { id: "faces", href: "#/t/faces", name: "Face cross-reference", short: "Faces", group: "People speaking",
    text: "Find the people of your reference photos across several videos.",
    icon: "M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm-5 8c0-3 2-5 5-5s5 2 5 5M17 10a2.5 2.5 0 1 0 0-5M16 14c3 0 5 2 5 5" },
  { id: "where", href: "#/t/where", name: "Where & when", short: "Where", group: "Place and origin",
    text: "Sounds, aircraft noise, shadows and weather: where and when it was recorded.",
    icon: "M12 21s7-6 7-11a7 7 0 1 0-14 0c0 5 7 11 7 11zm0-8.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z" },
  { id: "meta", href: "#/t/meta", name: "Metadata", short: "Meta", group: "Place and origin",
    text: "What a photo or video declares about device, time, place and software.",
    icon: "M6 3h9l4 4v14H6zM9 11h7M9 15h7M9 7h4" },
  { id: "reverse", href: "#/t/reverse", name: "Image provenance", short: "Origin", group: "Place and origin",
    text: "Key frames for reverse search, matches on this PC, differences between versions.",
    icon: "M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14zm5-2 6 6" },
  { id: "forensics", href: "#/t/forensics", name: "Media forensics", short: "Forensics", group: "Authenticity and reading",
    text: "Deepfake, generated and retouched material: maps to check by eye.",
    icon: "M12 3 4 6v6c0 5 3.500 8 8 9 4.500-1 8-4 8-9V6zM9 12l2 2 4-4" },
  { id: "ocr", href: "#/t/ocr", name: "Signs & plates", short: "OCR", group: "Authenticity and reading",
    text: "Frames of a video, shop signs, road signs and number plates.",
    icon: "M3 8h18v8H3zM7 12h2M11 12h2M15 12h2" },
  { id: "damaged", href: "#/t/damaged", name: "Damaged writing", short: "Restore", group: "Authenticity and reading",
    text: "Faded, stained, burnt or blurred text: enhanced versions, readings and marked guesses.",
    icon: "M5 3h14v18H5zM8 8h8M8 12h3M14 12h2M8 16h6" },
  { id: "shred", href: "#/t/shred", name: "Shredded pages", short: "Shred", group: "Authenticity and reading",
    text: "Put the strips or confetti of a shredded page back together.",
    icon: "M5 3h14v8H5zM6 14v7M10 14v5M14 14v7M18 14v5M3 11h18" },
];

export function ToolIcon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
