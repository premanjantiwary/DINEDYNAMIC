// ============================================================================
// DINEDYNAMIC: MULTIPLE-CHOICE KNAPSACK MEAL OPTIMIZER (MCKP)
// Core Invariant I1: Venue is shown only if at least one meal <= B
// Core Invariant I2: No recommended combo can ever exceed B
// ============================================================================

import { MenuItem, MealCombo, Paise } from '../types';

/**
 * Multiple-Choice Knapsack Optimizer
 * Partitions items into mutually exclusive groups (Mains, Beverages, Sides)
 * Picks at most 1 item per group to maximize sum(bayesianRating) subject to sum(price) <= budget.
 *
 * Time Complexity: O(|Groups| * (B / QUANTUM))
 * Quantized to 500 paise (₹5) steps for sub-millisecond execution.
 */
export class MealOptimizer {
  private static readonly QUANTUM_PAISE: Paise = 500; // ₹5 quantum step

  /**
   * Solves the optimal combo under strict budget constraint B
   */
  public static solveOptimalCombo(
    items: MenuItem[],
    budgetPaise: Paise,
    requiredGroups: ('main' | 'beverage')[] = ['main', 'beverage']
  ): MealCombo | null {
    if (budgetPaise <= 0 || items.length === 0) {
      return null;
    }

    // 1. Group items by CategoryGroup
    const groupsMap = new Map<string, MenuItem[]>();
    for (const item of items) {
      if (!groupsMap.has(item.categoryGroup)) {
        groupsMap.set(item.categoryGroup, []);
      }
      groupsMap.get(item.categoryGroup)!.push(item);
    }

    // Filter to available groups matching required groups
    const activeGroups: MenuItem[][] = [];
    for (const req of requiredGroups) {
      const g = groupsMap.get(req);
      if (g && g.length > 0) {
        activeGroups.push(g);
      } else {
        // If a required group is completely missing from the menu, we cannot form a full meal
        return null;
      }
    }

    if (activeGroups.length === 0) return null;

    // 2. Quantize budget
    const maxWeight = Math.floor(budgetPaise / this.QUANTUM_PAISE);
    if (maxWeight <= 0) return null;

    // DP Table: dp[groupIndex][weight] = max rating achievable
    // Parent Table: parent[groupIndex][weight] = item picked
    const numGroups = activeGroups.length;
    const dp: number[][] = Array.from({ length: numGroups + 1 }, () =>
      Array(maxWeight + 1).fill(-1)
    );
    const parent: (MenuItem | null)[][] = Array.from({ length: numGroups + 1 }, () =>
      Array(maxWeight + 1).fill(null)
    );

    // Base case: 0 groups picked with 0 cost has rating 0
    dp[0][0] = 0;

    // 3. Dynamic Programming Transitions
    for (let g = 1; g <= numGroups; g++) {
      const currentGroupItems = activeGroups[g - 1];

      for (let w = 0; w <= maxWeight; w++) {
        // If previous state is unreachable, skip
        if (dp[g - 1][w] < 0) continue;

        // Try picking each item in current group
        for (const item of currentGroupItems) {
          const itemWeight = Math.ceil(item.pricePaise / this.QUANTUM_PAISE);
          const nextWeight = w + itemWeight;

          if (nextWeight <= maxWeight) {
            const nextRating = dp[g - 1][w] + item.bayesianRating;

            // Maximize rating; tie-break by lower cost
            if (nextRating > dp[g][nextWeight]) {
              dp[g][nextWeight] = nextRating;
              parent[g][nextWeight] = item;
            }
          }
        }
      }
    }

    // 4. Find the best weight in the last group
    let bestWeight = -1;
    let maxRating = -1;
    for (let w = 0; w <= maxWeight; w++) {
      if (dp[numGroups][w] > maxRating) {
        maxRating = dp[numGroups][w];
        bestWeight = w;
      }
    }

    // No valid combination fit within budget
    if (bestWeight === -1 || maxRating < 0) {
      return null;
    }

    // 5. Backtrack to reconstruct the combo
    const selectedItems: MenuItem[] = [];
    let currentWeight = bestWeight;

    for (let g = numGroups; g >= 1; g--) {
      const item = parent[g][currentWeight];
      if (!item) {
        return null; // Safety assertion
      }
      selectedItems.unshift(item);
      const itemWeight = Math.ceil(item.pricePaise / this.QUANTUM_PAISE);
      currentWeight -= itemWeight;
    }

    const totalCost = selectedItems.reduce((acc, curr) => acc + curr.pricePaise, 0);

    // CRITICAL MATHEMATICAL INVARIANT ASSERTION (I2)
    if (totalCost > budgetPaise) {
      throw new Error(`CRITICAL INVARIANT VIOLATION: Combo cost ${totalCost} exceeds budget ${budgetPaise}`);
    }

    return {
      items: selectedItems,
      totalCostPaise: totalCost,
      combinedRating: Math.round(maxRating * 100) / 100
    };
  }
}
