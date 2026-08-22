import { useEffect, useRef, useState } from 'react';

export type AssistantModeState = 'idle' | 'listening' | 'thinking' | 'speaking';

export interface StrandsShaderProps {
  colors: string[];
  count: number;
  speed: number;
  amplitude: number;
  glow: number;
  hueShift: number;
  waviness: number;
  thickness: number;
  intensity: number;
  saturation: number;
}

const MODE_TARGETS: Record<AssistantModeState, Omit<StrandsShaderProps, 'hueShift'>> = {
  idle: {
    colors: ['#7C3AED', '#4C1D95', '#3B0764'],
    count: 2,
    speed: 0.15,
    amplitude: 0.3,
    glow: 1.4,
    waviness: 0.8,
    thickness: 0.5,
    intensity: 0.4,
    saturation: 1.0,
  },
  listening: {
    colors: ['#EF4444', '#7C3AED', '#06B6D4'],
    count: 3,
    speed: 0.3,
    amplitude: 0.3,
    glow: 2.2,
    waviness: 1.2,
    thickness: 0.7,
    intensity: 0.7,
    saturation: 1.5,
  },
  thinking: {
    colors: ['#7C3AED', '#06B6D4', '#EAB308'],
    count: 3,
    speed: 0.8,
    amplitude: 0.6,
    glow: 3.0,
    waviness: 1.5,
    thickness: 0.8,
    intensity: 0.8,
    saturation: 1.5,
  },
  speaking: {
    colors: ['#EF4444', '#7C3AED', '#06B6D4', '#EAB308'],
    count: 4,
    speed: 0.4,
    amplitude: 0.4,
    glow: 3.2,
    waviness: 1.0,
    thickness: 0.75,
    intensity: 0.85,
    saturation: 1.5,
  },
};

export function useAssistantState(
  mode: AssistantModeState,
  micVolume: number,
  ttsVolume: number = 0
) {
  const [hueShift, setHueShift] = useState<number>(0);
  const currentPropsRef = useRef<StrandsShaderProps>({
    ...MODE_TARGETS.idle,
    hueShift: 0,
  });
  const [lerpedProps, setLerpedProps] = useState<StrandsShaderProps>(currentPropsRef.current);

  useEffect(() => {
    let animId: number;
    let lastTime = performance.now();

    const lerp = (start: number, end: number, factor: number) => start + (end - start) * factor;

    const animate = (now: number) => {
      const delta = (now - lastTime) * 0.001;
      lastTime = now;

      // Dynamic targets based on audio reactivity
      const baseTarget = { ...MODE_TARGETS[mode] };
      if (mode === 'listening') {
        baseTarget.speed = 0.3 + micVolume * 0.9;
        baseTarget.amplitude = 0.3 + micVolume * 1.2;
        baseTarget.glow = 2.2 + micVolume * 1.2;
        baseTarget.intensity = 0.7 + micVolume * 0.3;
      } else if (mode === 'speaking') {
        const rms = ttsVolume > 0 ? ttsVolume : 0.4;
        baseTarget.speed = 0.4 + rms * 1.0;
        baseTarget.amplitude = 0.4 + rms * 1.3;
      }

      // Update hueShift
      let nextHue = currentPropsRef.current.hueShift;
      if (mode === 'thinking') {
        nextHue = (nextHue + delta * 0.3) % 1.0;
      } else if (mode === 'idle') {
        nextHue = (nextHue + delta * 0.05) % 1.0;
      }
      setHueShift(nextHue);

      // Smooth lerp for numeric properties (~15% step per frame for ~300ms transition)
      const factor = 0.12;
      const curr = currentPropsRef.current;
      const next: StrandsShaderProps = {
        colors: baseTarget.colors,
        count: Math.round(lerp(curr.count, baseTarget.count, factor)),
        speed: lerp(curr.speed, baseTarget.speed, factor),
        amplitude: lerp(curr.amplitude, baseTarget.amplitude, factor),
        glow: lerp(curr.glow, baseTarget.glow, factor),
        hueShift: nextHue,
        waviness: lerp(curr.waviness, baseTarget.waviness, factor),
        thickness: lerp(curr.thickness, baseTarget.thickness, factor),
        intensity: lerp(curr.intensity, baseTarget.intensity, factor),
        saturation: lerp(curr.saturation, baseTarget.saturation, factor),
      };

      currentPropsRef.current = next;
      setLerpedProps(next);

      animId = requestAnimationFrame(animate);
    };

    animId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(animId);
  }, [mode, micVolume, ttsVolume]);

  return lerpedProps;
}
