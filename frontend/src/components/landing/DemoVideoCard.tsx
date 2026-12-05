import { useRef, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Play } from "lucide-react";
import { DEMO_VIDEO } from "./demoVideo";

interface DemoVideoCardProps {
  onPlay: () => void;
}

// Poster card for the product demo. On hover (mouse only) it lifts, glows and plays a short silent preview;
// a click opens the full film. Nothing but the poster loads until someone hovers or clicks.
export function DemoVideoCard({ onPlay }: DemoVideoCardProps) {
  const preview = useRef<HTMLVideoElement>(null);
  const [previewing, setPreviewing] = useState(false);
  const reduceMotion = useReducedMotion();

  const start = (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" || reduceMotion || !preview.current) return;
    preview.current.currentTime = 0;
    preview.current.play().then(() => setPreviewing(true)).catch(() => {});
  };
  const stop = () => {
    preview.current?.pause();
    setPreviewing(false);
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, delay: 0.48 }}
      className="group relative mx-auto mt-14 max-w-4xl"
    >
      {/* Glow behind the card, brighter on hover */}
      <div className="pointer-events-none absolute -inset-6 rounded-[2rem] bg-accent/10 opacity-40 blur-3xl transition-opacity duration-500 group-hover:opacity-100" aria-hidden />
      <button
        type="button"
        onClick={onPlay}
        onPointerEnter={start}
        onPointerLeave={stop}
        aria-label={`Play the NewsAI product demo (${DEMO_VIDEO.duration})`}
        className="relative block w-full overflow-hidden rounded-2xl border border-border/60 bg-card shadow-2xl shadow-black/40 outline-none ring-accent/60 transition-all duration-500 ease-out hover:-translate-y-1 hover:border-accent/40 hover:shadow-[0_30px_80px_-20px_hsl(var(--accent)/0.35)] focus-visible:ring-2"
      >
        <div className="relative aspect-video">
          <img
            src={DEMO_VIDEO.poster}
            alt="NewsAI's Deep Analysis result for a news article: quality check, sentiment, tags, summary and a bias score"
            width={1280}
            height={720}
            loading="lazy"
            decoding="async"
            className="absolute inset-0 h-full w-full object-cover transition-transform duration-700 ease-out group-hover:scale-[1.03]"
          />
          <video
            ref={preview}
            src={DEMO_VIDEO.preview}
            muted
            loop
            playsInline
            preload="none"
            aria-hidden
            tabIndex={-1}
            className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-500 ${previewing ? "opacity-100" : "opacity-0"}`}
          />
          {/* Darken the bottom edge so the play control reads on any frame */}
          <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-transparent" />

          {/* Play control, bottom left so it never covers the poster's headline */}
          <div className="absolute bottom-4 left-4 flex items-center gap-3 rounded-full border border-white/10 bg-black/55 py-1.5 pl-1.5 pr-4 text-left backdrop-blur-md transition-colors duration-300 group-hover:border-accent/40 sm:bottom-6 sm:left-6 sm:py-2 sm:pl-2 sm:pr-5">
            <span className="relative flex h-9 w-9 items-center justify-center sm:h-11 sm:w-11">
              <span className="absolute inset-0 rounded-full bg-accent/40 opacity-0 group-hover:animate-ping group-hover:opacity-100" />
              <span className="relative flex h-full w-full items-center justify-center rounded-full bg-accent text-accent-foreground shadow-lg shadow-accent/30 transition-transform duration-300 ease-out group-hover:scale-110">
                <Play className="ml-0.5 h-4 w-4 fill-current sm:h-5 sm:w-5" />
              </span>
            </span>
            <span className="text-sm font-medium text-white sm:text-base">Watch the demo</span>
            <span className="font-mono text-xs text-white/60 sm:text-sm">{DEMO_VIDEO.duration}</span>
          </div>
        </div>
      </button>
    </motion.div>
  );
}
