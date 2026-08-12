import math
import statistics
from datetime import datetime, timedelta
from collections import defaultdict


class InventoryOptimizer:
    def __init__(self, demand_history, lead_time_days=7, holding_cost_rate=0.25,
                 ordering_cost=50, unit_cost=10, service_level=0.95):
        self.demand_history = list(demand_history)
        self.lead_time_days = lead_time_days
        self.holding_cost_rate = holding_cost_rate
        self.ordering_cost = ordering_cost
        self.unit_cost = unit_cost
        self.service_level = service_level
        self.n = len(self.demand_history)
        if self.n < 2:
            raise ValueError("Need at least 2 demand data points")

    def _z_score_for_service_level(self):
        z_scores = {
            0.90: 1.282,
            0.91: 1.341,
            0.92: 1.405,
            0.93: 1.476,
            0.94: 1.555,
            0.95: 1.645,
            0.96: 1.751,
            0.97: 1.881,
            0.98: 2.054,
            0.99: 2.326,
            0.995: 2.576,
            0.999: 3.090
        }
        closest = min(z_scores.keys(), key=lambda x: abs(x - self.service_level))
        return z_scores[closest]

    def _moving_average_forecast(self, window=None):
        if window is None:
            window = max(3, self.n // 4)
        window = min(window, self.n)
        return statistics.mean(self.demand_history[-window:])

    def _exponential_smoothing_forecast(self, alpha=0.3):
        if self.n == 0:
            return 0
        result = self.demand_history[0]
        for i in range(1, self.n):
            result = alpha * self.demand_history[i] + (1 - alpha) * result
        return result

    def _linear_trend_forecast(self):
        if self.n < 2:
            return self.demand_history[0] if self.demand_history else 0
        x_vals = list(range(self.n))
        y_vals = self.demand_history
        x_mean = sum(x_vals) / self.n
        y_mean = sum(y_vals) / self.n
        numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_vals, y_vals))
        denominator = sum((x - x_mean) ** 2 for x in x_vals)
        if denominator == 0:
            return y_mean
        slope = numerator / denominator
        intercept = y_mean - slope * x_mean
        return slope * self.n + intercept

    def demand_forecast(self):
        forecasts = {
            "moving_average": self._moving_average_forecast(),
            "exponential_smoothing": self._exponential_smoothing_forecast(),
            "linear_trend": self._linear_trend_forecast()
        }
        weights = {"moving_average": 0.3, "exponential_smoothing": 0.4, "linear_trend": 0.3}
        weighted_forecast = sum(forecasts[k] * weights[k] for k in forecasts)
        return {
            "weighted_forecast": max(0, weighted_forecast),
            "individual_forecasts": forecasts,
            "forecast_method": "ensemble"
        }

    def demand_variability(self):
        if self.n < 2:
            return {"std_dev": 0, "cv": 0, "range": 0}
        std_dev = statistics.stdev(self.demand_history)
        mean_demand = statistics.mean(self.demand_history)
        cv = std_dev / mean_demand if mean_demand > 0 else 0
        return {
            "std_dev": std_dev,
            "cv": cv,
            "range": max(self.demand_history) - min(self.demand_history),
            "mean": mean_demand,
            "median": statistics.median(self.demand_history)
        }

    def safety_stock(self):
        variability = self.demand_variability()
        z = self._z_score_for_service_level()
        safety_stock = z * variability["std_dev"] * math.sqrt(self.lead_time_days)
        return {
            "safety_stock": max(0, math.ceil(safety_stock)),
            "z_score": z,
            "service_level": self.service_level,
            "demand_std_dev": variability["std_dev"],
            "lead_time_days": self.lead_time_days
        }

    def reorder_point(self):
        forecast = self.demand_forecast()
        daily_demand = forecast["weighted_forecast"]
        safety = self.safety_stock()
        demand_during_lead_time = daily_demand * self.lead_time_days
        rop = demand_during_lead_time + safety["safety_stock"]
        return {
            "reorder_point": math.ceil(rop),
            "demand_during_lead_time": math.ceil(demand_during_lead_time),
            "safety_stock": safety["safety_stock"],
            "daily_demand_forecast": round(daily_demand, 2)
        }

    def economic_order_quantity(self):
        annual_demand = statistics.mean(self.demand_history) * 365
        if annual_demand <= 0 or self.unit_cost <= 0:
            return {"eoq": 0, "error": "Invalid demand or cost"}
        holding_cost_per_unit = self.unit_cost * self.holding_cost_rate
        eoq_squared = (2 * annual_demand * self.ordering_cost) / holding_cost_per_unit
        eoq = math.sqrt(eoq_squared)
        orders_per_year = annual_demand / eoq if eoq > 0 else 0
        total_ordering_cost = orders_per_year * self.ordering_cost
        average_inventory = eoq / 2
        total_holding_cost = average_inventory * holding_cost_per_unit
        total_annual_cost = total_ordering_cost + total_holding_cost
        return {
            "eoq": math.ceil(eoq),
            "annual_demand": round(annual_demand, 0),
            "orders_per_year": round(orders_per_year, 1),
            "total_annual_cost": round(total_annual_cost, 2),
            "average_inventory": round(average_inventory, 1)
        }

    def abc_analysis(self, items):
        if not items:
            return {"A": [], "B": [], "C": [], "classifications": {}}
        total_value = sum(item.get("unit_cost", 0) * item.get("quantity", 0) for item in items)
        if total_value == 0:
            return {"A": [], "B": [], "C": [], "classifications": {}}
        sorted_items = sorted(
            items,
            key=lambda x: x.get("unit_cost", 0) * x.get("quantity", 0),
            reverse=True
        )
        cumulative = 0
        classifications = {"A": [], "B": [], "C": []}
        for item in sorted_items:
            item_value = item.get("unit_cost", 0) * item.get("quantity", 0)
            cumulative += item_value
            pct = cumulative / total_value
            item_id = item.get("item_id", item.get("sku", "unknown"))
            if pct <= 0.80:
                classifications["A"].append(item_id)
            elif pct <= 0.95:
                classifications["B"].append(item_id)
            else:
                classifications["C"].append(item_id)
        summary = {
            "total_items": len(items),
            "total_value": round(total_value, 2),
            "A_count": len(classifications["A"]),
            "B_count": len(classifications["B"]),
            "C_count": len(classifications["C"]),
            "A_value_pct": round(sum(
                i.get("unit_cost", 0) * i.get("quantity", 0)
                for i in sorted_items if i.get("item_id", i.get("sku")) in classifications["A"]
            ) / total_value * 100, 1) if total_value > 0 else 0
        }
        return {"classifications": classifications, "summary": summary}

    def stockout_risk(self, current_inventory):
        forecast = self.demand_forecast()
        variability = self.demand_variability()
        daily_demand = forecast["weighted_forecast"]
        demand_std = variability["std_dev"]
        if daily_demand <= 0:
            return {"risk_probability": 0, "days_until_stockout": float('inf')}
        expected_demand_lt = daily_demand * self.lead_time_days
        demand_std_lt = demand_std * math.sqrt(self.lead_time_days)
        if demand_std_lt <= 0:
            stockout_risk = 1.0 if current_inventory < expected_demand_lt else 0.0
        else:
            z_score = (current_inventory - expected_demand_lt) / demand_std_lt
            stockout_risk = self._normal_cdf(-z_score)
        days_until_stockout = current_inventory / daily_demand if daily_demand > 0 else float('inf')
        safety = self.safety_stock()
        days_until_rop = max(0, (current_inventory - safety["safety_stock"])) / daily_demand if daily_demand > 0 else 0
        return {
            "risk_probability": round(stockout_risk, 4),
            "days_until_stockout": round(days_until_stockout, 1),
            "days_until_reorder_point": round(days_until_rop, 1),
            "current_inventory": current_inventory,
            "reorder_point": safety["safety_stock"] + math.ceil(expected_demand_lt)
        }

    def _normal_cdf(self, x):
        a1 = 0.254829592
        a2 = -0.284496736
        a3 = 1.421413741
        a4 = -1.453152027
        a5 = 1.061405429
        p = 0.3275911
        sign = 1 if x >= 0 else -1
        x = abs(x) / math.sqrt(2)
        t = 1.0 / (1.0 + p * x)
        y = 1.0 - (((((a5 * t + a4) * t) + a3) * t + a2) * t + a1) * t * math.exp(-x * x)
        return 0.5 * (1.0 + sign * y)

    def calculate_reorder(self, current_inventory, item_data=None):
        forecast = self.demand_forecast()
        rop = self.reorder_point()
        eoq = self.economic_order_quantity()
        safety = self.safety_stock()
        stockout = self.stockout_risk(current_inventory)
        variability = self.demand_variability()
        reorder_needed = current_inventory <= rop["reorder_point"]
        suggested_order_qty = eoq["eoq"] if reorder_needed else 0
        return {
            "reorder_point": rop["reorder_point"],
            "economic_order_qty": eoq["eoq"],
            "safety_stock": safety["safety_stock"],
            "stockout_risk": stockout["risk_probability"],
            "days_until_stockout": stockout["days_until_stockout"],
            "abc_class": None,
            "demand_forecast": {
                "daily": round(forecast["weighted_forecast"], 2),
                "weekly": round(forecast["weighted_forecast"] * 7, 2),
                "monthly": round(forecast["weighted_forecast"] * 30, 2)
            },
            "reorder_needed": reorder_needed,
            "suggested_order_quantity": suggested_order_qty,
            "current_inventory": current_inventory,
            "demand_variability": {
                "std_dev": round(variability["std_dev"], 2),
                "coefficient_of_variation": round(variability["cv"], 4)
            },
            "service_level": self.service_level,
            "lead_time_days": self.lead_time_days
        }


def predict_restock(demand_history, current_inventory, lead_time_days=7,
                     holding_cost_rate=0.25, ordering_cost=50, unit_cost=10,
                     service_level=0.95):
    optimizer = InventoryOptimizer(
        demand_history=demand_history,
        lead_time_days=lead_time_days,
        holding_cost_rate=holding_cost_rate,
        ordering_cost=ordering_cost,
        unit_cost=unit_cost,
        service_level=service_level
    )
    return optimizer.calculate_restock(current_inventory)


def classify_inventory(items):
    optimizer = InventoryOptimizer(demand_history=[1])
    return optimizer.abc_analysis(items)


if __name__ == "__main__":
    demand = [50, 55, 48, 60, 52, 58, 45, 62, 55, 50,
              48, 53, 61, 57, 49, 54, 63, 56, 51, 59]
    result = predict_restock(demand, current_inventory=200, lead_time_days=7)
    print(f"Reorder Point: {result['reorder_point']}")
    print(f"EOQ: {result['economic_order_qty']}")
    print(f"Safety Stock: {result['safety_stock']}")
    print(f"Stockout Risk: {result['stockout_risk']:.2%}")
    print(f"Reorder Needed: {result['reorder_needed']}")
