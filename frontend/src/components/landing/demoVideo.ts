// The product demo film and its companions in public/demo/ (rendered with Remotion outside this repo).
// To replace the film, re-encode it as H.264 with +faststart under the same names.
export const DEMO_VIDEO = {
  mp4: "/demo/newsai-demo.mp4", // H.264 + AAC, 1080p, faststart: plays everywhere and streams at once
  poster: "/demo/newsai-demo-poster.webp",
  preview: "/demo/newsai-demo-preview.mp4", // short silent loop for the hover state
  captions: "/demo/newsai-demo.en.vtt",
  duration: "2:53",
} as const;
