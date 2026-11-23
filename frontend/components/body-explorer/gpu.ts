/**
 * What kind of 3D rendering this browser offers, detected once per page load:
 * - "none": no WebGL; show the flat illustration instead of a canvas.
 * - "software": WebGL emulated on the CPU (SwiftShader, llvmpipe; machines without a usable GPU, CI runners).
 *   Continuous rendering with bloom would keep the main thread busy and make the page unresponsive,
 *   so the scenes use their light mode and render only on demand.
 * - "hardware": a real GPU; full quality.
 */
export type GpuTier = "none" | "software" | "hardware";

let cached: GpuTier | undefined;

export function detectGpu(): GpuTier {
  if (cached) return cached;
  try {
    const canvas = document.createElement("canvas");
    const gl = (canvas.getContext("webgl2") ?? canvas.getContext("webgl")) as WebGLRenderingContext | null;
    if (!gl) return (cached = "none");
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = String(info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    cached = /swiftshader|llvmpipe|softpipe|software|basic render/i.test(renderer) ? "software" : "hardware";
  } catch {
    cached = "none";
  }
  return cached;
}

export const noopSubscribe = () => () => {};

const MOBILE_QUERY = "(max-width: 767px)";

/** Phone-sized viewport (matchMedia subscription and snapshot for useSyncExternalStore). */
export function subscribeMobile(cb: () => void) {
  const m = window.matchMedia(MOBILE_QUERY);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
}
export const isMobileViewport = () => window.matchMedia(MOBILE_QUERY).matches;
