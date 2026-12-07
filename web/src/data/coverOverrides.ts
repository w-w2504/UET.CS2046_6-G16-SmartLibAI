import { GENERATED_CATALOG_COVERS } from './coverOverrides.generated';

export interface CoverOverride {
  url: string;
  sourceUrl?: string;
  sourceLabel: string;
}

// The catalog uses procedural WebP covers keyed by the exact book_id.
// These are SmartLibAI illustrations, not original publisher artwork.
export const COVER_OVERRIDES: Record<string, CoverOverride> = GENERATED_CATALOG_COVERS;
