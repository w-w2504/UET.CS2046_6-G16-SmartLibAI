import { GENERATED_CATALOG_COVERS } from './coverOverrides.generated';

export interface CoverOverride {
  url: string;
  sourceUrl?: string;
  sourceLabel: string;
}

// The shared catalog uses one generated SVG per book. Local-only image files
// are intentionally not imported into this distribution mapping.
export const COVER_OVERRIDES: Record<string, CoverOverride> = GENERATED_CATALOG_COVERS;