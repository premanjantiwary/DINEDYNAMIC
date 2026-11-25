// ============================================================================
// DINEDYNAMIC: POSTGIS GEOSPATIAL SEARCH ENGINE
// Uses ST_DWithin on WGS84 geography(Point, 4326) with GiST spatial indexing
// Prunes venues by both physical walking distance in Dehradun and hard budget B
// ============================================================================

import { VenueSearchFilter, VenueSummary } from '../types';
import { MealOptimizer } from './knapsack';

export class SpatialVenueSearch {
  /**
   * Generates the optimized PostgreSQL query utilizing PostGIS spatial index
   */
  public static buildSearchQuery(filter: VenueSearchFilter): { sql: string; params: any[] } {
    const sql = `
      SELECT 
        v.id,
        v.slug,
        v.name,
        v.tagline,
        v.hub_area,
        v.min_spend_paise,
        v.avg_spend_paise,
        v.bill_accuracy_score,
        v.cover_image_url,
        v.vibe_tags,
        ROUND(ST_Distance(v.location, ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography)) AS distance_meters,
        json_agg(
          json_build_object(
            'id', m.id,
            'name', m.name,
            'pricePaise', m.price_paise,
            'categoryGroup', c.category_group,
            'isVeg', m.is_veg,
            'bayesianRating', m.bayesian_score
          )
        ) FILTER (WHERE m.id IS NOT NULL) AS menu_items_json
      FROM venues v
      JOIN menu_categories c ON c.venue_id = v.id
      JOIN menu_items m ON m.category_id = c.id AND m.is_available = true
      WHERE 
        v.is_active = true
        -- Spatial Pruning: ST_DWithin uses GiST R-Tree index
        AND ST_DWithin(
          v.location, 
          ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography, 
          $3
        )
        -- Hard Budget Filter: Venue's absolute minimum spend must not exceed user budget
        AND v.min_spend_paise <= $4
        ${filter.vibeTag ? 'AND $5 = ANY(v.vibe_tags)' : ''}
      GROUP BY v.id
      ORDER BY distance_meters ASC;
    `;

    const params: any[] = [
      filter.longitude,
      filter.latitude,
      filter.maxRadiusMeters,
      filter.userBudgetPaise
    ];

    if (filter.vibeTag) {
      params.push(filter.vibeTag);
    }

    return { sql, params };
  }

  /**
   * Processes database results, executes Knapsack optimization for each venue,
   * and enforces Invariant I1 (drops venues where no combo fits the budget).
   */
  public static processVenueResults(rows: any[], budgetPaise: number): VenueSummary[] {
    const verifiedVenues: VenueSummary[] = [];

    for (const row of rows) {
      const menuItems = row.menu_items_json || [];

      // Run multiple-choice knapsack solver
      const optimalCombo = MealOptimizer.solveOptimalCombo(menuItems, budgetPaise);

      // CRITICAL INVARIANT I1:
      // If no valid meal combination fits the user's hard budget, drop the venue!
      if (!optimalCombo) {
        continue;
      }

      verifiedVenues.push({
        id: row.id,
        slug: row.slug,
        name: row.name,
        tagline: row.tagline,
        hubArea: row.hub_area,
        distanceMeters: Number(row.distance_meters),
        minSpendPaise: Number(row.min_spend_paise),
        avgSpendPaise: Number(row.avg_spend_paise),
        billAccuracyScore: Number(row.bill_accuracy_score),
        coverImageUrl: row.cover_image_url,
        vibeTags: row.vibe_tags,
        optimalCombo
      });
    }

    return verifiedVenues;
  }
}
