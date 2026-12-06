"use client";

import { useEffect, useRef } from "react";
import { createBrain, type Brain, type BrainColors } from "./brain-engine";

const LIGHT: BrainColors = { ink: "#151515", lime: "#D4FF45", coral: "#FF725E", lavender: "#B9A7FF", bg: "#FBF9F4" };
const DARK: BrainColors = { ink: "#F5F2EA", lime: "#D4FF45", coral: "#FF725E", lavender: "#B9A7FF", bg: "#1F1F1D" };

type Props = {
  /**
   * loop     the hero story on a 12 s clock; writes data-phase (0..4) on the
   *          nearest [data-brain-stage] so DOM overlays can follow.
   * network  assembles once when seen, then stays alive; `hub` lights a capability.
   * finale   brain → finished video frame, driven by the nearest [data-scene]'s --p.
   */
  variant: "loop" | "network" | "finale";
  tone?: "light" | "dark";
  hub?: number;
  paused?: boolean;
  /**
   * network only: 0..1 how much signal travels through the links. Driven by the
   * caller's real state, so the organism is calm when idle and alive when work
   * is executing. Falls back to the assemble ramp when omitted.
   */
  energy?: number;
  count?: number;
  scale?: number;
  /** Brain centre as a fraction of the canvas: [desktop, small screens]. */
  center?: [number, number];
  centerSmall?: [number, number];
  scaleSmall?: number;
  className?: string;
};

export const LOOP_SECONDS = 12;

export function BrainCanvas({ variant, tone = "light", hub = -1, paused = false, energy, count, scale, center, centerSmall, scaleSmall, className }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const brainRef = useRef<Brain | null>(null);
  const hubRef = useRef(hub);
  const energyRef = useRef(energy);
  const pausedRef = useRef(paused);
  const reduceRef = useRef(false);
  hubRef.current = hub;
  energyRef.current = energy;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    reduceRef.current = reduce;
    const small = window.innerWidth < 720;
    const brain = createBrain(canvas, {
      count: count ?? (small ? 110 : 180),
      colors: tone === "dark" ? DARK : LIGHT,
      scale: small ? scaleSmall ?? scale : scale,
      center: small ? centerSmall ?? center : center,
      fps: small ? 30 : undefined,
    });
    brainRef.current = brain;
    const stage = canvas.closest<HTMLElement>("[data-brain-stage]");
    const scene = canvas.closest<HTMLElement>("[data-scene]");
    const s = brain.state;
    let clock = 0;
    let seen = false;
    let assemble = 0;

    if (variant === "loop") {
      brain.onFrame((_, dt) => {
        clock = (clock + dt) % LOOP_SECONDS;
        const t = clock;
        // 0 scatter · 1 converge · 2 think · 3 concept · 4 expand, then release.
        let phase = 0;
        s.from = "scatter";
        s.to = "brain";
        if (t < 1.6) {
          s.mix = 0;
          s.energy = 0;
        } else if (t < 4.4) {
          phase = 1;
          s.mix = (t - 1.6) / 2.8;
          s.energy = s.mix * 0.5;
        } else if (t < 6) {
          phase = 2;
          s.mix = 1;
          s.energy = 1;
        } else if (t < 7.2) {
          phase = 3;
          s.mix = 1;
          s.energy = 0.8;
        } else if (t < 10.9) {
          phase = 4;
          s.mix = 1;
          s.energy = 0.55;
        } else {
          phase = 0;
          s.mix = 1 - (t - 10.9) / 1.1;
          s.energy = 0;
        }
        s.hub = phase === 2 ? Math.floor(((t - 4.4) / 1.6) * 7) % 7 : phase >= 3 ? 3 : -1;
        if (stage && stage.dataset.phase !== String(phase)) stage.dataset.phase = String(phase);
      });
    } else if (variant === "network") {
      s.from = "scatter";
      s.to = "brain";
      brain.onFrame((_, dt) => {
        if (seen && assemble < 1) assemble = Math.min(1, assemble + dt / 2.2);
        s.mix = assemble;
        s.energy = energyRef.current ?? (0.25 + assemble * 0.55);
        s.hub = assemble >= 1 ? hubRef.current : -1;
      });
    } else {
      s.from = "brain";
      s.to = "frame";
      s.energy = 0.7;
      brain.onFrame(() => {
        const p = Number(scene?.style.getPropertyValue("--p") || 0);
        s.mix = Math.min(1, Math.max(0, (p - 0.18) / 0.55));
        s.energy = 0.8 * (1 - s.mix);
      });
    }

    // A paused network is a held frame: assembled, no signal. Used for the
    // offline/disconnected state so it reads as static, not as a frozen crash.
    if (pausedRef.current) {
      s.from = "scatter";
      s.to = "brain";
      s.mix = 1;
      s.energy = 0;
      s.hub = -1;
    }

    if (reduce) {
      // One still: the resolved state of each variant.
      s.mix = 1;
      s.energy = 0;
      if (variant === "loop" && stage) stage.dataset.phase = "4";
      s.hub = variant === "network" && !pausedRef.current ? hubRef.current : -1;
      brain.still();
      return () => brain.destroy();
    }

    let onScreen = false;
    // The loop waits until the page has hydrated and gone idle, so the canvas
    // never competes with first paint or first input.
    let ready = false;
    const sync = () => {
      if (ready && onScreen && !document.hidden && !pausedRef.current && !reduceRef.current) brain.start();
      else brain.stop();
    };
    const arm = () => {
      ready = true;
      sync();
    };
    // Safari has no requestIdleCallback; a short timer does the same job there.
    const hasIdle = "requestIdleCallback" in window;
    const armTimer = hasIdle ? 0 : window.setTimeout(arm, 600);
    let idleHandle = 0;
    if (hasIdle) idleHandle = window.requestIdleCallback(arm, { timeout: 1500 });
    brain.still();
    const io = new IntersectionObserver(
      ([e]) => {
        onScreen = e.isIntersecting;
        if (onScreen) seen = true;
        sync();
      },
      { rootMargin: "5% 0px 5% 0px" },
    );
    io.observe(canvas);
    document.addEventListener("visibilitychange", sync);
    (brain as Brain & { sync?: () => void }).sync = sync;

    const fine = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    const move = (ev: PointerEvent) => {
      const r = canvas.getBoundingClientRect();
      brain.setPointer([ev.clientX - r.left, ev.clientY - r.top]);
    };
    const leave = () => brain.setPointer(null);
    const host = stage ?? canvas;
    if (fine) {
      host.addEventListener("pointermove", move, { passive: true });
      host.addEventListener("pointerleave", leave, { passive: true });
    }

    return () => {
      if (armTimer) window.clearTimeout(armTimer);
      if (idleHandle) window.cancelIdleCallback?.(idleHandle);
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
      host.removeEventListener("pointermove", move);
      host.removeEventListener("pointerleave", leave);
      brain.destroy();
      brainRef.current = null;
    };
    // The engine is created once per mount; live values flow through refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variant, tone]);

  useEffect(() => {
    const b = brainRef.current as (Brain & { sync?: () => void }) | null;
    if (!b) return;
    pausedRef.current = paused;
    if (paused) {
      // Hold an explicit resolved frame rather than the last animated one.
      b.state.from = "scatter";
      b.state.to = "brain";
      b.state.mix = 1;
      b.state.energy = 0;
      b.state.hub = -1;
      b.still();
    }
    b.sync?.();
  }, [paused]);

  // A live change to the reduced-motion preference re-resolves the frame.
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => {
      const b = brainRef.current as (Brain & { sync?: () => void }) | null;
      if (!b) return;
      reduceRef.current = mq.matches;
      if (mq.matches) {
        b.state.mix = 1;
        b.state.energy = 0;
        b.state.hub = variant === "network" && !pausedRef.current ? hubRef.current : -1;
        b.still();
      }
      b.sync?.();
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [variant]);

  useEffect(() => {
    // With reduced motion there is no loop, so a hub change redraws the still.
    const b = brainRef.current;
    if (b && variant === "network" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      b.state.hub = hub;
      b.still();
    }
  }, [hub, variant]);

  return <canvas ref={ref} className={className} aria-hidden="true" />;
}
