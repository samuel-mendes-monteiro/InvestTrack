// Spring presets from .claude/skills/motion-design-ui/SKILL.md: movement is
// always a spring, with a light overshoot (one pass, 3-8%) on entrances.
import type {SpringConfig} from 'remotion';

/** UI entrance: fast, ~5% overshoot. */
export const SPRING_SNAPPY: Partial<SpringConfig> = {damping: 14, stiffness: 180, mass: 0.9};
/** Large elements (device mockup): heavier, ~3% overshoot. */
export const SPRING_HEAVY: Partial<SpringConfig> = {damping: 18, stiffness: 120, mass: 1.2};
/** Kinetic typography: lively, ~6-8% overshoot. */
export const SPRING_POP: Partial<SpringConfig> = {damping: 12, stiffness: 200, mass: 0.7};
/** Camera (zoom, pan): no visible overshoot. */
export const SPRING_CAMERA: Partial<SpringConfig> = {damping: 26, stiffness: 90, mass: 1};
/** Exits and transitions: no overshoot. */
export const SPRING_EXIT: Partial<SpringConfig> = {damping: 200};
