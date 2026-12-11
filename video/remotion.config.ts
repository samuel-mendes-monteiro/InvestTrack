// Render settings shared by Studio and the CLI. See .claude/skills/remotion-video/SKILL.md.
import {Config} from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setJpegQuality(95);
Config.setCodec('h264');
Config.setCrf(18);
Config.setPixelFormat('yuv420p');

// Optional: render with another Chrome (e.g. Playwright's headless shell) if
// Remotion's own fails to start ("icudtl.dat not found in bundle").
if (process.env.REMOTION_BROWSER) Config.setBrowserExecutable(process.env.REMOTION_BROWSER);
