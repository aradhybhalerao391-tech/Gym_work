"use client";

import * as React from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useReducedMotion } from "motion/react";

let scrollTriggerRegistered = false;
function ensureScrollTrigger() {
  if (!scrollTriggerRegistered) {
    gsap.registerPlugin(ScrollTrigger);
    scrollTriggerRegistered = true;
  }
}

/** Editorial word-by-word entrance for hero statements. */
export function WordReveal({
  text,
  accent = [],
  className = "",
  delay = 0.05,
}: {
  text: string;
  accent?: string[];
  className?: string;
  delay?: number;
}) {
  const ref = React.useRef<HTMLSpanElement | null>(null);
  const reduce = useReducedMotion();
  const words = text.split(/\s+/).filter(Boolean);
  const accentSet = React.useMemo(() => new Set(accent.map((w) => w.toLowerCase())), [accent]);

  React.useLayoutEffect(() => {
    if (reduce || !ref.current) return;
    const targets = ref.current.querySelectorAll<HTMLElement>("[data-word]");
    if (!targets.length) return;
    const ctx = gsap.context(() => {
      gsap.fromTo(
        targets,
        { yPercent: 112, rotate: 2.5 },
        { yPercent: 0, rotate: 0, duration: 1.05, stagger: 0.05, ease: "power4.out", delay },
      );
    }, ref);
    return () => ctx.revert();
  }, [reduce, delay, text]);

  return (
    <span ref={ref} className={className}>
      {words.map((word, idx) => {
        const bare = word.replace(/[^\p{L}\p{N}'’-]/gu, "").toLowerCase();
        const isAccent = accentSet.has(bare);
        return (
          <React.Fragment key={`${word}-${idx}`}>
            <span className="inline-block overflow-hidden pb-[0.09em] align-bottom -mb-[0.09em]">
              <span
                data-word
                className={`inline-block will-change-transform ${isAccent ? "rg-serif-italic text-[var(--rg-gold)]" : ""}`}
              >
                {word}
              </span>
            </span>
            {idx < words.length - 1 ? " " : null}
          </React.Fragment>
        );
      })}
    </span>
  );
}

/** Fade-and-rise reveal on scroll. Reduced motion renders content immediately. */
export function Reveal({
  children,
  className = "",
  delay = 0,
  y = 22,
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
  y?: number;
}) {
  const ref = React.useRef<HTMLDivElement | null>(null);
  const reduce = useReducedMotion();

  React.useLayoutEffect(() => {
    if (reduce || !ref.current) return;
    ensureScrollTrigger();
    const el = ref.current;
    const ctx = gsap.context(() => {
      gsap.fromTo(
        el,
        { autoAlpha: 0, y },
        {
          autoAlpha: 1,
          y: 0,
          duration: 0.85,
          delay,
          ease: "power3.out",
          scrollTrigger: { trigger: el, start: "top 91%", once: true },
        },
      );
    }, el);
    return () => ctx.revert();
  }, [reduce, delay, y]);

  return (
    <div ref={ref} className={className}>
      {children}
    </div>
  );
}

/** Very subtle scroll-linked drift for editorial imagery. */
export function ImageDrift({
  children,
  className = "",
  strength = 2.5,
}: {
  children: React.ReactNode;
  className?: string;
  strength?: number;
}) {
  const wrapRef = React.useRef<HTMLDivElement | null>(null);
  const innerRef = React.useRef<HTMLDivElement | null>(null);
  const reduce = useReducedMotion();

  React.useLayoutEffect(() => {
    if (reduce || !wrapRef.current || !innerRef.current) return;
    ensureScrollTrigger();
    const wrap = wrapRef.current;
    const inner = innerRef.current;
    const ctx = gsap.context(() => {
      gsap.fromTo(
        inner,
        { yPercent: -strength },
        {
          yPercent: strength,
          ease: "none",
          scrollTrigger: { trigger: wrap, start: "top bottom", end: "bottom top", scrub: 0.6 },
        },
      );
    }, wrap);
    return () => ctx.revert();
  }, [reduce, strength]);

  return (
    <div ref={wrapRef} className={`overflow-hidden ${className}`}>
      <div ref={innerRef} className="h-full w-full scale-[1.06] will-change-transform">
        {children}
      </div>
    </div>
  );
}

/** Restrained number count-up for hero stats. */
export function CountUp({
  value,
  className = "",
  duration = 1.1,
  suffix = "",
}: {
  value: number;
  className?: string;
  duration?: number;
  suffix?: string;
}) {
  const reduce = useReducedMotion();
  const [display, setDisplay] = React.useState(value);

  React.useEffect(() => {
    if (reduce || !Number.isFinite(value)) {
      setDisplay(value);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const from = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / (duration * 1000));
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplay(Math.round(from + (value - from) * eased));
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration, reduce]);

  return (
    <span className={className}>
      {display}
      {suffix}
    </span>
  );
}
