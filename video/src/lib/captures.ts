// What video/capture/capture.ts recorded: file names, page sizes, where the
// key elements are (layout.json) and when the clicks happened (clicks.json).
import {staticFile} from 'remotion';
import type {Format} from './theme';
import landscapeLayout from '../../public/captures/landscape/layout.json';
import verticalLayout from '../../public/captures/vertical/layout.json';
import clicks from '../../public/captures/clicks.json';

export type Box = {x: number; y: number; width: number; height: number; text: string};

/** CSS size of the page viewport and how many image pixels per CSS pixel. */
export const PAGE = {
  landscape: {width: 1920, height: 1080, scale: 2, suffix: '@2x'},
  vertical: {width: 360, height: 640, scale: 3, suffix: '@3x'},
} as const;

export const capture = (format: Format, name: string) =>
  staticFile(`captures/${format}/${name}${PAGE[format].suffix}.png`);
export const captureVideo = (format: Format, name: string) => staticFile(`captures/${format}/${name}.mp4`);

const LAYOUT = {landscape: landscapeLayout, vertical: verticalLayout};

export function anchor(format: Format, page: string, name: string): Box {
  const box = (LAYOUT[format] as Record<string, Record<string, Box | null>>)[page]?.[name];
  if (!box) throw new Error(`no anchor ${page} ${name} for ${format}: run capture.ts layout`);
  return box;
}

type Click = {scene: string; ms: number; x: number; y: number};
export function click(format: Format, take: string, scene: string): Click {
  const c = (clicks as Record<string, Click[]>)[`${format}-${take}`]?.find((k) => k.scene === scene);
  if (!c) throw new Error(`no click ${scene} in ${format}-${take}: run capture.ts ${take}`);
  return c;
}
