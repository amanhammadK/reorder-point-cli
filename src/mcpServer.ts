import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { processItem } from "./core.js";
const server = new Server({ name: "inventory-restock-predictor", version: "1.0.0" }, { capabilities: { tools: {} } });
server.setRequestHandler("tools/list", async () => ({
  tools: [{
    name: "predict_restock",
    description: "Calculate reorder point, safety stock, and EOQ for inventory management",
    inputSchema: {
      type: "object",
      properties: {
        input: {
          type: "string",
          description: "JSON string with historicalDemand (array), currentStock (number), and optional leadTimeDays"
        },
        params: {
          type: "object",
          properties: {
            leadTimeDays: { type: "number", description: "Supplier lead time in days" },
            serviceLevel: { type: "number", description: "Target service level (0-1)" },
            orderingCost: { type: "number", description: "Cost per order" },
            holdingCost: { type: "number", description: "Holding cost per unit per year" }
          }
        }
      },
      required: ["input"]
    }
  }]
}));
server.setRequestHandler("tools/call", async (req) => {
  const { name, arguments: args } = req.params;
  if (name === "predict_restock") return { content: [{ type: "text", text: JSON.stringify(await processItem(args.input, args.params)) }] };
  throw new Error("Unknown tool: " + name);
});
export { server };
