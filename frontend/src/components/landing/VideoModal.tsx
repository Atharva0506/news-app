import { useEffect } from "react";
import { X } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { DEMO_VIDEO } from "./demoVideo";

interface VideoModalProps {
    isOpen: boolean;
    onClose: () => void;
}

export function VideoModal({ isOpen, onClose }: VideoModalProps) {
    useEffect(() => {
        if (!isOpen) return;
        const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [isOpen, onClose]);

    return (
        <AnimatePresence>
            {isOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center isolate" role="dialog" aria-modal="true" aria-label="NewsAI product demo">
                    {/* Backdrop */}
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        onClick={onClose}
                        className="absolute inset-0 bg-black/80 backdrop-blur-sm"
                    />

                    {/* Modal Content */}
                    <motion.div
                        initial={{ scale: 0.95, opacity: 0 }}
                        animate={{ scale: 1, opacity: 1 }}
                        exit={{ scale: 0.95, opacity: 0 }}
                        className="relative w-full max-w-5xl aspect-video bg-black rounded-lg shadow-2xl overflow-hidden mx-4"
                    >
                        <button
                            onClick={onClose}
                            aria-label="Close video"
                            className="absolute top-4 right-4 z-10 p-2 rounded-full bg-black/50 hover:bg-black/70 text-white transition-colors"
                        >
                            <X className="w-6 h-6" />
                        </button>

                        {/* The poster shows at once; the film streams from the first frames (faststart), not after a full download. */}
                        <video
                            className="w-full h-full"
                            controls
                            autoPlay
                            playsInline
                            preload="metadata"
                            poster={DEMO_VIDEO.poster}
                        >
                            <source src={DEMO_VIDEO.mp4} type="video/mp4" />
                            <track kind="captions" src={DEMO_VIDEO.captions} srcLang="en" label="English" />
                            Your browser does not support the video tag.
                        </video>
                    </motion.div>
                </div>
            )}
        </AnimatePresence>
    );
}
