import { useReducedMotion } from "motion/react";

// Motion tokens (blueprint §7 / motion-foundations values).
// One easing curve for tweened entrances, two springs for physical ones,
// durations kept short so the demo never feels laggy. No layout-property
// animation: entrances are opacity + a small translateY only.
export const MOTION_DURATION = {
  fast: 0.18,
  normal: 0.35,
};

export const MOTION_EASE_SMOOTH = [0.22, 1, 0.36, 1];

export const MOTION_DISTANCE = {
  beat: 8,
  panel: 12,
};

export const MOTION_STAGGER = 0.06;

// Spring presets (motion-foundations values).
export const SPRING_SNAPPY = { type: "spring", stiffness: 420, damping: 34, mass: 1 };
export const SPRING_GENTLE = { type: "spring", stiffness: 260, damping: 30, mass: 1 };

// Beat entrance variants for a given reduced-motion preference.
// Reduced: opacity only, <=0.2s, no transform at all.
export function beatVariants(reduceMotion) {
  if (reduceMotion) {
    return {
      hidden: { opacity: 0 },
      show: { opacity: 1, transition: { duration: MOTION_DURATION.fast, ease: "linear" } },
    };
  }
  return {
    hidden: { opacity: 0, y: MOTION_DISTANCE.beat },
    show: { opacity: 1, y: 0, transition: SPRING_GENTLE },
  };
}

// Panel/state-swap variants (AnimatePresence keyed stage states).
export function panelVariants(reduceMotion) {
  if (reduceMotion) {
    return {
      hidden: { opacity: 0 },
      show: { opacity: 1, transition: { duration: MOTION_DURATION.fast, ease: "linear" } },
      exit: { opacity: 0, transition: { duration: MOTION_DURATION.fast, ease: "linear" } },
    };
  }
  return {
    hidden: { opacity: 0, y: MOTION_DISTANCE.panel },
    show: {
      opacity: 1,
      y: 0,
      transition: { duration: MOTION_DURATION.normal, ease: MOTION_EASE_SMOOTH },
    },
    exit: {
      opacity: 0,
      y: -MOTION_DISTANCE.beat,
      transition: { duration: MOTION_DURATION.fast, ease: MOTION_EASE_SMOOTH },
    },
  };
}

// Verdict stamp-in: a gentle spring "stamp" (scale settle), opacity-only
// when reduced motion is requested.
export function stampVariants(reduceMotion) {
  if (reduceMotion) {
    return {
      hidden: { opacity: 0 },
      show: { opacity: 1, transition: { duration: MOTION_DURATION.fast, ease: "linear" } },
    };
  }
  return {
    hidden: { opacity: 0, scale: 1.12, rotate: -2 },
    show: { opacity: 1, scale: 1, rotate: 0, transition: SPRING_SNAPPY },
  };
}

// Single entry point for components: wraps motion's useReducedMotion and
// hands out ready-to-use transition/variant values so no component
// hard-codes durations or checks the media query itself.
export function useSafeMotion() {
  const reduce = useReducedMotion();
  const reduceMotion = Boolean(reduce);
  return {
    reduceMotion,
    durationFast: reduceMotion ? 0 : MOTION_DURATION.fast,
    durationNormal: reduceMotion ? 0 : MOTION_DURATION.normal,
    easeSmooth: MOTION_EASE_SMOOTH,
    springSnappy: reduceMotion ? { duration: 0 } : SPRING_SNAPPY,
    springGentle: reduceMotion ? { duration: 0 } : SPRING_GENTLE,
    staggerChildren: reduceMotion ? 0 : MOTION_STAGGER,
    beat: beatVariants(reduceMotion),
    panel: panelVariants(reduceMotion),
    stamp: stampVariants(reduceMotion),
  };
}
