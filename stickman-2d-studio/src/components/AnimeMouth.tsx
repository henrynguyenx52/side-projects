import React from 'react';
import type {Emotion, MouthShape} from '../types';

const LINE = '#3A221B';
const INSIDE = '#8F3338';
const TONGUE = '#E47B84';
const TEETH = '#FFFFFF';
const LIP_SHADOW = '#D9A589';

export interface AnimeMouthProps {
  shape: MouthShape;
  emotion: Emotion;
  /** +1 facing right, -1 facing left */
  dir: number;
  uid: string;
  scale?: number;
}

/**
 * Crisp 2D Japanese anime 9-viseme mouth sprite set (Rhubarb A-H, X).
 * Designed at ~56px wide centered at (0, 0), reusable for both SVG anime rigs
 * and PNG-tuber character overlays.
 */
export const AnimeMouth: React.FC<AnimeMouthProps> = ({
  shape,
  emotion,
  dir,
  uid,
  scale = 1,
}) => {
  const sx = dir * scale;
  const sy = scale;

  switch (shape) {
    case 'A':
      // Closed lips (M, B, P)
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <path
            d="M -16 1 Q 0 -2 16 1"
            fill="none"
            stroke={LINE}
            strokeWidth={3.6}
            strokeLinecap="round"
          />
          <path
            d="M -6 6 Q 0 8 6 6"
            fill="none"
            stroke={LIP_SHADOW}
            strokeWidth={2}
            strokeLinecap="round"
            opacity={0.7}
          />
        </g>
      );

    case 'B':
      // Slightly parted clenched teeth (K, S, T, EE)
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <path
            d="M -19 -5 Q 0 -8 19 -5 Q 18 7 0 8 Q -18 7 -19 -5 Z"
            fill={TEETH}
            stroke={LINE}
            strokeWidth={3.2}
            strokeLinejoin="round"
          />
          <line
            x1={-15}
            y1={1}
            x2={15}
            y2={1}
            stroke="#C9B8B2"
            strokeWidth={1.6}
            strokeLinecap="round"
          />
        </g>
      );

    case 'C': {
      // Mid-open talking anime D-mouth (EH, AE)
      const clipId = `am-c-${uid}`;
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <defs>
            <clipPath id={clipId}>
              <path d="M -20 -8 Q 0 -10 20 -8 Q 18 14 0 15 Q -18 14 -20 -8 Z" />
            </clipPath>
          </defs>
          <path
            d="M -20 -8 Q 0 -10 20 -8 Q 18 14 0 15 Q -18 14 -20 -8 Z"
            fill={INSIDE}
          />
          <g clipPath={`url(#${clipId})`}>
            <rect x={-22} y={-11} width={44} height={7} rx={2} fill={TEETH} />
            <ellipse cx={0} cy={14} rx={14} ry={7.5} fill={TONGUE} />
          </g>
          <path
            d="M -20 -8 Q 0 -10 20 -8 Q 18 14 0 15 Q -18 14 -20 -8 Z"
            fill="none"
            stroke={LINE}
            strokeWidth={3.2}
            strokeLinejoin="round"
          />
        </g>
      );
    }

    case 'D': {
      // Wide open expressive anime mouth (AA, AH)
      const clipId = `am-d-${uid}`;
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <defs>
            <clipPath id={clipId}>
              <path d="M -22 -10 Q 0 -12 22 -10 Q 20 20 0 21 Q -20 20 -22 -10 Z" />
            </clipPath>
          </defs>
          <path
            d="M -22 -10 Q 0 -12 22 -10 Q 20 20 0 21 Q -20 20 -22 -10 Z"
            fill={INSIDE}
          />
          <g clipPath={`url(#${clipId})`}>
            <rect x={-24} y={-12} width={48} height={8} rx={2} fill={TEETH} />
            <ellipse cx={0} cy={19} rx={16} ry={10} fill={TONGUE} />
          </g>
          <path
            d="M -22 -10 Q 0 -12 22 -10 Q 20 20 0 21 Q -20 20 -22 -10 Z"
            fill="none"
            stroke={LINE}
            strokeWidth={3.2}
            strokeLinejoin="round"
          />
        </g>
      );
    }

    case 'E': {
      // Rounded mid-open (AO, ER)
      const clipId = `am-e-${uid}`;
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <defs>
            <clipPath id={clipId}>
              <ellipse cx={0} cy={2} rx={13} ry={12} />
            </clipPath>
          </defs>
          <ellipse cx={0} cy={2} rx={13} ry={12} fill={INSIDE} />
          <g clipPath={`url(#${clipId})`}>
            <ellipse cx={0} cy={12} rx={10} ry={6} fill={TONGUE} />
          </g>
          <ellipse
            cx={0}
            cy={2}
            rx={13}
            ry={12}
            fill="none"
            stroke={LINE}
            strokeWidth={3.2}
          />
        </g>
      );
    }

    case 'F':
      // Tight O / W / OO
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <ellipse
            cx={0}
            cy={2}
            rx={8.5}
            ry={9.5}
            fill={INSIDE}
            stroke={LINE}
            strokeWidth={3.2}
          />
          <ellipse cx={0} cy={8} rx={5.5} ry={3.2} fill={TONGUE} />
        </g>
      );

    case 'G':
      // Upper teeth on lower lip (F, V)
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <path
            d="M -17 -4 Q 0 -6 17 -4 Q 15 4 0 5 Q -15 4 -17 -4 Z"
            fill={TEETH}
            stroke={LINE}
            strokeWidth={3}
            strokeLinejoin="round"
          />
          <path
            d="M -14 5 Q 0 10 14 5"
            fill="none"
            stroke={LINE}
            strokeWidth={2.8}
            strokeLinecap="round"
          />
        </g>
      );

    case 'H': {
      // Raised tongue (L)
      const clipId = `am-h-${uid}`;
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <defs>
            <clipPath id={clipId}>
              <path d="M -18 -7 Q 0 -9 18 -7 Q 16 12 0 13 Q -16 12 -18 -7 Z" />
            </clipPath>
          </defs>
          <path
            d="M -18 -7 Q 0 -9 18 -7 Q 16 12 0 13 Q -16 12 -18 -7 Z"
            fill={INSIDE}
          />
          <g clipPath={`url(#${clipId})`}>
            <rect x={-19} y={-9} width={38} height={6} rx={2} fill={TEETH} />
            <path d="M -11 11 Q 0 -1 11 11 Z" fill={TONGUE} />
          </g>
          <path
            d="M -18 -7 Q 0 -9 18 -7 Q 16 12 0 13 Q -16 12 -18 -7 Z"
            fill="none"
            stroke={LINE}
            strokeWidth={3.2}
            strokeLinejoin="round"
          />
        </g>
      );
    }

    case 'X':
    default: {
      // Idle anime mouth modulated by emotion
      if (emotion === 'smug') {
        return (
          <g transform={`scale(${sx}, ${sy})`}>
            <path
              d="M -14 3 Q 2 7 18 -3"
              fill="none"
              stroke={LINE}
              strokeWidth={3.4}
              strokeLinecap="round"
            />
          </g>
        );
      }
      if (emotion === 'shocked') {
        return (
          <g transform={`scale(${sx}, ${sy})`}>
            <ellipse
              cx={0}
              cy={2}
              rx={7}
              ry={8.5}
              fill={INSIDE}
              stroke={LINE}
              strokeWidth={3.2}
            />
          </g>
        );
      }
      if (emotion === 'angry') {
        return (
          <g transform={`scale(${sx}, ${sy})`}>
            <path
              d="M -15 6 Q 0 -3 15 6"
              fill="none"
              stroke={LINE}
              strokeWidth={3.6}
              strokeLinecap="round"
            />
          </g>
        );
      }
      if (emotion === 'annoyed' || emotion === 'squint') {
        return (
          <g transform={`scale(${sx}, ${sy})`}>
            <path
              d="M -14 3 Q 0 0 14 2"
              fill="none"
              stroke={LINE}
              strokeWidth={3.2}
              strokeLinecap="round"
            />
          </g>
        );
      }
      // neutral gentle anime smile
      return (
        <g transform={`scale(${sx}, ${sy})`}>
          <path
            d="M -13 1 Q 0 6 14 0"
            fill="none"
            stroke={LINE}
            strokeWidth={3.2}
            strokeLinecap="round"
          />
        </g>
      );
    }
  }
};
