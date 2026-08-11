interface InventoryParams {
  leadTimeDays?: number;
  serviceLevel?: number;
  demandStdDev?: number;
  orderingCost?: number;
  holdingCost?: number;
}

interface InventoryResult {
  reorderPoint: number;
  safetyStock: number;
  economicOrderQuantity: number;
  averageDemand: number;
  demandVariability: number;
  serviceLevel: number;
  recommendations: string[];
}

export async function processItem(input: string, params: InventoryParams = {}): Promise<any> {
  const parsed = JSON.parse(input);
  const { historicalDemand = [], currentStock = 0, leadTimeDays } = parsed;
  const lt = leadTimeDays ?? params.leadTimeDays ?? 7;
  const serviceLevel = params.serviceLevel ?? 0.95;
  const orderingCost = params.orderingCost ?? 50;
  const holdingCost = params.holdingCost ?? 5;
  if (historicalDemand.length === 0) throw new Error("historicalDemand must be non-empty");
  const avgDemand = historicalDemand.reduce((a: number, b: number) => a + b, 0) / historicalDemand.length;
  const demandVar = variance(historicalDemand);
  const demandStdDev = Math.sqrt(demandVar);
  const zScore = zForServiceLevel(serviceLevel);
  const safetyStock = Math.ceil(zScore * demandStdDev * Math.sqrt(lt));
  const reorderPoint = Math.ceil(avgDemand * lt + safetyStock);
  const annualDemand = avgDemand * 365;
  const eoq = Math.ceil(Math.sqrt((2 * annualDemand * orderingCost) / holdingCost));
  const recommendations: string[] = [];
  if (currentStock <= reorderPoint) {
    recommendations.push(`URGENT: Current stock (${currentStock}) is at or below reorder point (${reorderPoint}). Place order immediately.`);
  } else if (currentStock <= reorderPoint + safetyStock) {
    recommendations.push(`WARNING: Current stock (${currentStock}) is within safety stock zone. Plan reorder soon.`);
  } else {
    recommendations.push(`Stock level OK. Current: ${currentStock}, Reorder point: ${reorderPoint}`);
  }
  if (demandStdDev / avgDemand > 0.5) {
    recommendations.push("High demand variability detected. Consider increasing safety stock or reducing lead time.");
  }
  const daysOfStock = currentStock / avgDemand;
  if (daysOfStock < lt + 3) {
    recommendations.push(`Only ${daysOfStock.toFixed(1)} days of stock remaining (lead time: ${lt} days).`);
  }
  const result: InventoryResult = {
    reorderPoint,
    safetyStock,
    economicOrderQuantity: eoq,
    averageDemand: Math.round(avgDemand * 100) / 100,
    demandVariability: Math.round(demandStdDev * 100) / 100,
    serviceLevel,
    recommendations
  };
  return { ...result, timestamp: new Date().toISOString() };
}

function variance(arr: number[]): number {
  const mean = arr.reduce((a, b) => a + b, 0) / arr.length;
  return arr.reduce((s, v) => s + (v - mean) ** 2, 0) / arr.length;
}

function zForServiceLevel(sl: number): number {
  const zTable: Record<number, number> = { 0.90: 1.282, 0.91: 1.341, 0.92: 1.405, 0.93: 1.476, 0.94: 1.555, 0.95: 1.645, 0.96: 1.751, 0.97: 1.881, 0.98: 2.054, 0.99: 2.326 };
  const keys = Object.keys(zTable).map(Number).sort((a, b) => a - b);
  for (const k of keys) {
    if (sl <= k) return zTable[k];
  }
  return 2.326;
}
