import React from 'react';
import Strands from './Strands';
import { StrandsShaderProps } from '../hooks/useAssistantState';

interface AssistantCanvasProps {
  shaderProps: StrandsShaderProps;
  performanceMode?: boolean;
}

export const AssistantCanvas: React.FC<AssistantCanvasProps> = ({ shaderProps, performanceMode = false }) => {
  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        width: '100vw',
        height: '100vh',
        zIndex: 0,
        pointerEvents: 'none',
      }}
    >
      <Strands
        colors={shaderProps.colors}
        count={shaderProps.count}
        speed={shaderProps.speed}
        amplitude={shaderProps.amplitude}
        glow={shaderProps.glow}
        hueShift={shaderProps.hueShift}
        waviness={shaderProps.waviness}
        thickness={shaderProps.thickness}
        intensity={shaderProps.intensity}
        saturation={shaderProps.saturation}
        spread={1}
        taper={3}
        scale={1.5}
        glass={false}
        performanceMode={performanceMode}
      />
    </div>
  );
};
