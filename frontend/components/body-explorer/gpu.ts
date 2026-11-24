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

/**
 * Image-based lighting (drei `<Environment>`) renders a cube map and pre-filters it (PMREM) on the main thread when a
 * canvas is created. With software WebGL that was a single ~7 s task at 1 CPU, and the dashboard's canvas is created
 * again each time the page is shown (Cache Components keeps pages in `<Activity>`), so the page froze with stale data
 * on screen after every return (PR #1 CI, 2026-11-24). Light quality (software WebGL, or a phone-sized viewport)
 * therefore lights the model with the scene's direct lights plus an ambient fill (`LIGHT_MODE_AMBIENT`) instead.
 * High quality (desktop with a real GPU) is unchanged.
 */
export const usesEnvironmentLighting = (quality: "high" | "light") => quality === "high";

/** Ambient fill that replaces image-based lighting in light quality, so the model is not darker there. */
export const LIGHT_MODE_AMBIENT = 0.6;

export const noopSubscribe = () => () => {};

const MOBILE_QUERY = "(max-width: 767px)";

/** Phone-sized viewport (matchMedia subscription and snapshot for useSyncExternalStore). */
export function subscribeMobile(cb: () => void) {
  const m = window.matchMedia(MOBILE_QUERY);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
}
export const isMobileViewport = () => window.matchMedia(MOBILE_QUERY).matches;
